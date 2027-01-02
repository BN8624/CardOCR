//! Fail-closed, explicit review workbook. Unresolved original values are true blank cells.
use super::*;
use rust_xlsxwriter::Worksheet;
use std::collections::{BTreeMap, BTreeSet};

const KEYS: [&str; 21] = [
    "issuer",
    "card",
    "date",
    "merchant",
    "approval_no",
    "original_amount",
    "cancel",
    "installment_months",
    "note",
    "statement_month",
    "installment_round",
    "billed_principal",
    "fee",
    "billed_amount",
    "remaining",
    "benefit_type",
    "benefit_amount",
    "foreign_currency",
    "foreign_amount",
    "points",
    "type",
];
const ADJ_KEYS: [&str; 9] = [
    "page",
    "date",
    "merchant",
    "original_amount",
    "process_date",
    "process_amount",
    "process_result",
    "location",
    "note",
];
const ADJ_HEADERS: [&str; 9] = [
    "원본 쪽",
    "이용일",
    "가맹점",
    "이용금액",
    "처리일",
    "처리금액",
    "처리결과",
    "위치",
    "적요",
];
#[derive(Clone, Eq, PartialEq, Ord, PartialOrd, Debug)]
pub(super) struct IssueKey {
    adj: bool,
    index: usize,
    field: String,
}
#[derive(Debug)]
pub(super) struct ReviewCheck {
    name: String,
    metric: String,
    printed: Option<i64>,
    printed_verified: bool,
    known: Option<i64>,
    delta: Option<i64>,
    missing: Option<usize>,
    scope_rows: Option<usize>,
    known_rows: usize,
    passed: bool,
}
pub(super) struct ReviewInfo {
    issues: BTreeMap<IssueKey, Vec<String>>,
    globals: Vec<String>,
    checks: Vec<ReviewCheck>,
    pub(super) candidates: BTreeMap<IssueKey, i64>,
    pub(super) cell_count: usize,
    pub(super) row_count: usize,
}
pub(super) fn review_path(path: &Path) -> PathBuf {
    let stem = path.file_stem().unwrap_or_default().to_string_lossy();
    path.with_file_name(format!("{stem}_검토필요.xlsx"))
}
fn structural_check_scope(c: &Check, r: &Row) -> bool {
    c.page.is_none_or(|v| r.page == Some(v))
        && c.statement_scope.as_ref().is_none_or(|v| r.statement_scope.as_ref() == Some(v))
        && c.card.as_ref().is_none_or(|v| r.card.as_ref() == Some(v))
}
pub(super) fn check_month_scope_ok(c: &Check, bank: &[Row]) -> bool {
    let Some(month) = c.statement_month.as_deref() else { return true; };
    if !is_month(month) { return false; }
    // Never select only the convenient rows of a control by an unattested
    // or absent month. Every row in the structural scope needs evidence to
    // either belong to or be excluded from a month-selected monetary sum.
    let mut found=false;
    for r in bank.iter().filter(|r| structural_check_scope(c,r)) {
        if !scope_month_evidence_ok(r) || invalid_optional_month_evidence(r) || flagged(r,"statement_month") { return false; }
        if r.statement_month.as_deref()==Some(month) { found=true; }
    }
    found
}
pub(super) fn matches_check(c: &Check, r: &Row) -> bool {
    structural_check_scope(c,r)
        && c.statement_month.as_deref().is_none_or(|v| {
            is_month(v) && scope_month_evidence_ok(r)
                && !invalid_optional_month_evidence(r)
                && !flagged(r,"statement_month")
                && r.statement_month.as_deref()==Some(v)
        })
}
const CHARGE_FIELDS: [&str; 3] = ["billed_principal", "fee", "billed_amount"];
fn charge_conflict(r: &Row) -> bool {
    match (r.billed_principal, r.fee, r.billed_amount) {
        (Some(a), Some(b), Some(c)) => a.checked_add(b) != Some(c),
        _ => false,
    }
}
fn unresolved_charge_conflict(r: &Row, k: &str) -> bool {
    if !CHARGE_FIELDS.contains(&k) || !charge_conflict(r) {
        return false;
    }
    let confirmed = CHARGE_FIELDS
        .iter()
        .filter(|f| r.confirmed_fields.iter().any(|x| x == **f))
        .count();
    // Conflicting values carrying all three stale proof markers are not evidence.
    confirmed == 3 || !r.confirmed_fields.iter().any(|x| x == k)
}
fn flagged(r: &Row, k: &str) -> bool {
    unresolved_charge_conflict(r, k)
        || r.field_issues.get(k).is_some_and(|v| !v.is_empty())
        || (k == "billed_amount"
            && (r
                .field_issues
                .get("billed_principal")
                .is_some_and(|v| !v.is_empty())
                || r.field_issues.get("fee").is_some_and(|v| !v.is_empty())))
        || (k == "installment_months"
            && r.field_issues
                .get("installment")
                .is_some_and(|v| !v.is_empty()))
        || (k == "installment_round"
            && r.field_issues
                .get("installment")
                .is_some_and(|v| !v.is_empty()))
}
fn raw_number(r: &Row, k: &str) -> Option<i64> {
    match k {
        "original_amount" => r.original_amount,
        "billed_principal" => r.billed_principal,
        "fee" => r.fee,
        "billed_amount" => r.billed_amount,
        "remaining" => r.remaining,
        "benefit_amount" => r.benefit_amount,
        "points" => r.points,
        "process_amount" => r.process_amount,
        "rows" => Some(1),
        _ => None,
    }
}
fn known_metric(k: &str) -> bool {
    matches!(
        k,
        "rows"
            | "original_amount"
            | "billed_principal"
            | "fee"
            | "billed_amount"
            | "remaining"
            | "benefit_amount"
            | "points"
            | "process_amount"
    )
}
fn legal_blank(p: &Parsed, r: &Row, k: &str, is_adj: bool) -> bool {
    if is_adj {
        return false;
    }
    // Blank is a demonstrated non-applicable contribution, never a guessed 0.
    // Only the named layouts' optional columns can have this semantics.
    let allowed = matches!(
        (p.issuer.as_str(), k),
        ("SHINHAN", "fee" | "benefit_amount" | "remaining" | "points")
            | ("SAMSUNG", "fee" | "benefit_amount" | "remaining" | "points")
            | ("HYUNDAI", "benefit_amount" | "remaining" | "points")
    );
    (allowed && r.confirmed_blank_fields.iter().any(|v| v == k))
        || (p.issuer == "SAMSUNG"
            && nonbilling_row_shape(r)
            && matches!(
                k,
                "original_amount"
                    | "billed_principal"
                    | "fee"
                    | "billed_amount"
                    | "remaining"
                    | "points"
            ))
}
pub(super) fn strict_metric(p: &Parsed, r: &Row, k: &str, is_adj: bool) -> Option<i64> {
    if k == "rows" {
        return Some(1);
    }
    if !known_metric(k) || flagged(r, k) {
        return None;
    }
    if let Some(value) = raw_number(r, k) {
        return (-MAX_SAFE_AMOUNT..=MAX_SAFE_AMOUNT)
            .contains(&value)
            .then_some(value);
    }
    legal_blank(p, r, k, is_adj).then_some(0)
}
fn add(map: &mut BTreeMap<IssueKey, Vec<String>>, adj: bool, index: usize, k: &str, msg: &str) {
    let x = map
        .entry(IssueKey {
            adj,
            index,
            field: k.into(),
        })
        .or_default();
    if !x.iter().any(|s| s == msg) {
        x.push(msg.into());
    }
}
fn key_has(map: &BTreeMap<IssueKey, Vec<String>>, adj: bool, index: usize, k: &str) -> bool {
    map.get(&IssueKey {
        adj,
        index,
        field: k.into(),
    })
    .is_some_and(|v| !v.is_empty())
}
fn collect_row(
    p: &Parsed,
    map: &mut BTreeMap<IssueKey, Vec<String>>,
    r: &Row,
    i: usize,
    adj: bool,
    proved_pages: &BTreeSet<u32>,
    mixed_user_segments: &BTreeSet<u32>,
) {
    for (k, vs) in &r.field_issues {
        for v in vs {
            add(map, adj, i, k, v);
        }
    }
    if !r.page.is_some_and(|x| p.covered_pages.contains(&x)) {
        add(map, adj, i, "source", "원본 상세 페이지 범위 미확인");
    }
    if !r.page.is_some_and(|n| proved_pages.contains(&n)) {
        add(
            map,
            adj,
            i,
            "source",
            "원본 물리행 증거 미확정 (확정부분합에서 제외)",
        );
    }
    if r.page
        .is_some_and(|n| p.unread_pages.iter().any(|v| v.page == n))
    {
        add(
            map,
            adj,
            i,
            "source",
            "원본 쪽이 상세 확인 및 미판독으로 중복 선언됨: 확정부분합에서 제외",
        );
    }
    if text(&r.merchant).trim().is_empty() {
        add(map, adj, i, "merchant", "가맹점 또는 명시 조정 설명 미판독");
    }
    if !r.date.as_deref().is_some_and(exact_iso_date) && (adj || independently_installment_month_day(p,r).is_none()) {
        add(map, adj, i, "date", "원문 이용일 미확정");
    }
    if invalid_optional_month_evidence(r) {
        add(map, adj, i, "statement_month", "청구월 또는 검산 월 근거 형식/상충 확인 필요");
    }
    if adj {
        if !r.process_date.as_deref().is_some_and(exact_iso_date) {
            add(map, adj, i, "process_date", "원문 처리일 미확정");
        }
        if r.original_amount.is_none() {
            add(map, adj, i, "original_amount", "원문 조정 이용금액 미확정");
        }
        if r.process_amount.is_none() && r.billed_amount.is_none() {
            add(map, adj, i, "process_amount", "원문 처리금액 미확정");
        }
    } else {
        let linked = independently_nonbilling(p, i);
        if !linked {
            let issuer = p.issuer.as_str();
            if matches!(issuer, "NH" | "HYUNDAI" | "SAMSUNG" | "KB") && r.original_amount.is_none()
            {
                add(map, adj, i, "original_amount", "원문 이용금액 미확정");
            }
            if matches!(issuer, "NH" | "HYUNDAI" | "SAMSUNG" | "SHINHAN")
                && r.billed_principal.is_none()
            {
                add(map, adj, i, "billed_principal", "원문 당월 원금 미확정");
            }
            if matches!(issuer, "NH" | "HYUNDAI") && r.fee.is_none() {
                add(map, adj, i, "fee", "원문 당월 수수료 미확정");
            }
            if r.billed_amount.is_none() {
                add(
                    map,
                    adj,
                    i,
                    "billed_amount",
                    "원문 당월 결제금액 또는 그 계산 근거 미확정",
                );
            }
        }
        if r.date_blank_eligible == Some(true)
            && !matches!(
                r.date_source.as_deref(),
                Some("policy_period_end" | "policy_latest_printed")
            )
        {
            add(
                map,
                adj,
                i,
                "date",
                "무일자 부수항목 업무규칙의 원문 근거 미확정",
            );
        }
        if matches!(
            r.date_source.as_deref(),
            Some("policy_period_end" | "policy_latest_printed")
        ) {
            let d = independently_policy_date(p, r);
            if !d.as_ref().is_some_and(|(src, v)| {
                r.date_source.as_deref() == Some(*src)
                    && r.date.as_deref() == Some(v.as_str())
                    && r.policy_evidence_date.as_deref() == Some(v.as_str())
                    && r.date_role.as_deref() == Some("ancillary_policy")
            }) {
                add(
                    map,
                    adj,
                    i,
                    "date",
                    "업무규칙 날짜의 독립 재검산 근거 불일치",
                );
            }
        }
        let user_date = r.date_source.as_deref() == Some("user");
        let user_month = r.period_source.as_deref() == Some("user");
        if (user_date || r.source_date.as_deref().is_some_and(partial_date))
            && r.segment_start_page.is_some_and(|page| mixed_user_segments.contains(&page)) {
            add(map, adj, i, "date", "혼합 연도 구간의 일괄 이용연도 사용 금지");
        }
        let by_scan = r.date_source.as_deref() == Some("scan");
        if by_scan && !scan_date_holds(p, r) {
            add(map, adj, i, "date", "스캔 날짜로 정한 연도의 근거 불일치");
        }
        if p.issuer == "HYUNDAI" && !user_date && !by_scan
            && r.source_date.as_deref().is_some_and(partial_date)
            && r.date.as_deref().and_then(date_parts).is_some() {
            add(map, adj, i, "date", "연도 없는 원문 이용일의 확장 근거 미확인");
        }
        if user_date || user_month {
            let c = p
                .verified_segments
                .iter()
                .find(|c| Some(c.start_page) == r.segment_start_page && c.attestation);
            if user_date
                && !c.is_some_and(|v| {
                    r.date.as_deref().and_then(date_parts).is_some_and(|d| v.transaction_year.is_none_or(|y| d.0 == y))
                        && (p.issuer != "HYUNDAI" || r.statement_month.as_deref().is_none_or(|m| m == v.statement_month))
                })
            {
                add(map, adj, i, "date", "사용자 제공 이용연도와 구간 불일치");
            }
            if p.issuer == "HYUNDAI" && user_date
                && !c.is_some_and(|v| hyundai_user_date_is_most_recent(r, v)) {
                add(map, adj, i, "date", "사용자 이용연도가 청구월 말일 이전 가장 최근 원문 월일과 불일치");
            }
            if user_month
                && !c.is_some_and(|v| {
                    r.statement_month.as_deref() == Some(v.statement_month.as_str())
                })
            {
                add(
                    map,
                    adj,
                    i,
                    "statement_month",
                    "사용자 제공 청구월과 구간 불일치",
                );
            }
        }
    }
    if !adj && charge_conflict(r) {
        for k in CHARGE_FIELDS {
            if unresolved_charge_conflict(r, k) {
                add(
                    map,
                    adj,
                    i,
                    k,
                    "당월 원금·수수료·결제금액 상충: 독립 원문 근거로 어느 값이 틀렸는지 확정하지 못함",
                );
            }
        }
    }
    for k in [
        "original_amount",
        "billed_principal",
        "fee",
        "billed_amount",
        "remaining",
        "benefit_amount",
        "points",
        "process_amount",
    ] {
        if raw_number(r, k).is_some_and(|v| !(-MAX_SAFE_AMOUNT..=MAX_SAFE_AMOUNT).contains(&v)) {
            add(map, adj, i, k, "Excel 숫자 정확 범위 초과");
        }
    }
    if key_has(map, adj, i, "billed_principal") || key_has(map, adj, i, "fee") {
        if !adj {
            add(
                map,
                adj,
                i,
                "billed_amount",
                "원금 또는 수수료 미확정으로 계산 근거 불명",
            );
        }
    }
    if key_has(map, adj, i, "installment") {
        add(map, adj, i, "installment_months", "할부 기간 미확정");
        add(map, adj, i, "installment_round", "할부 회차 미확정");
    }
}
fn is_confirmed_metric(
    p: &Parsed,
    r: &Row,
    index: usize,
    adj: bool,
    k: &str,
    map: &BTreeMap<IssueKey, Vec<String>>,
) -> Option<i64> {
    if key_has(map, adj, index, "source") || (k != "rows" && key_has(map, adj, index, k)) {
        return None;
    }
    strict_metric(p, r, k, adj)
}
fn full_page_scope(p: &Parsed) -> bool {
    let mut a = BTreeSet::new();
    p.unread_pages.is_empty()
        && p.source_page_count > 0
        && p.covered_pages
            .iter()
            .all(|v| *v > 0 && *v as usize <= p.source_page_count && a.insert(*v))
        && p.excluded_pages.iter().all(|v| {
            v.page > 0
                && v.page as usize <= p.source_page_count
                && !v.reason.trim().is_empty()
                && a.insert(v.page)
        })
        && a.len() == p.source_page_count
}
fn candidate_scope_ok(
    p: &Parsed,
    c: &Check,
    adj: bool,
    indices: &[usize],
    unknown: usize,
    k: &str,
    map: &BTreeMap<IssueKey, Vec<String>>,
) -> bool {
    if adj
        || k == "rows"
        || !c.printed_control_verified
        || !c.candidate_scope_verified
        || !check_month_scope_ok(c, &p.rows)
        || c.statement_scope
            .as_deref()
            .is_none_or(|v| v.trim().is_empty())
        || !p.errors.is_empty() // do not allocate a residual across uncertain document structure
        || !full_page_scope(p)
        || !physical_evidence_errors(p).is_empty()
    {
        return false;
    }
    let name = match c.count_control_name.as_ref() {
        Some(n) if !n.trim().is_empty() => n,
        _ => return false,
    };
    let ct = p
        .checks
        .iter()
        .filter(|x| {
            x.name == *name
                && x.metric.as_deref() == Some("rows")
                && x.printed_control_verified
                && x.page == c.page
                && x.statement_month == c.statement_month
                && x.statement_scope == c.statement_scope
                && x.card == c.card
                && x.ok
                && x.expected == Some(indices.len() as i64)
                && x.actual == x.expected
        })
        .count();
    if ct != 1 {
        return false;
    }
    let mut sources = BTreeSet::new();
    for i in indices {
        let r = &p.rows[*i];
        if !r.page.is_some_and(|page| {
            p.physical_required_pages.contains(&page)
                && p.physical_pages.iter().any(|v| v.page == page)
        }) || r.physical_row_id.is_none()
        {
            return false;
        }
        if !r
            .source
            .as_deref()
            .is_some_and(|s| !s.trim().is_empty() && sources.insert((r.page, s)))
        {
            return false;
        }
        if *i == unknown {
            // Parser must explicitly declare that the observed partial digits
            // permit an arithmetic *candidate* for this exact field.
            if raw_number(r, k).is_some() || !r.arithmetic_candidate_fields.iter().any(|v| v == k) {
                return false;
            }
        } else if is_confirmed_metric(p, r, *i, adj, k, map).is_none()
            || !(r.confirmed_fields.iter().any(|v| v == k)
                || raw_number(r, k).is_none() && legal_blank(p, r, k, adj))
        {
            return false;
        }
    }
    true
}
pub(super) fn build_review(p: &Parsed, s: &Summary) -> ReviewInfo {
    let mut issues = BTreeMap::new();
    let (proved_pages, _) = physical_evidence(p);
    let mixed_user_segments = hyundai_mixed_user_segments(p);
    for (i, r) in p.rows.iter().enumerate() {
        collect_row(p, &mut issues, r, i, false, &proved_pages, &mixed_user_segments);
    }
    for (i, r) in p.adjustments.iter().enumerate() {
        collect_row(p, &mut issues, r, i, true, &proved_pages, &mixed_user_segments);
    }
    // Values outside a successful printed scope are not part of a confirmed
    // document total. Keep a separate row-level review reason, not a fake 0.
    for (adj, i, k) in monetary_scope_issues(p) {
        add(
            &mut issues,
            adj,
            i,
            k,
            if k == "fee_scope" {
                "수수료/청구액의 성공한 원문 검산 범위 미확인"
            } else {
                "주요 금액의 성공한 원문 검산 범위 미확인"
            },
        );
    }
    // Same physical row ID is structural uncertainty, not a legitimate repeated
    // transaction. Keep both source positions visible but do not double count.
    for (adj, bank) in [(false, &p.rows), (true, &p.adjustments)] {
        let mut ids: BTreeMap<(Option<u32>, &str), Vec<usize>> = BTreeMap::new();
        for (i, r) in bank.iter().enumerate() {
            if let Some(source) = r.source.as_deref().filter(|x| !x.trim().is_empty()) {
                ids.entry((r.page, source)).or_default().push(i);
            }
        }
        for ix in ids.values().filter(|v| v.len() > 1) {
            for &i in ix {
                add(
                    &mut issues,
                    adj,
                    i,
                    "source",
                    "같은 원본 페이지·행 위치 반복 — 거래의 완전성 미확정",
                );
                for k in [
                    "original_amount",
                    "billed_principal",
                    "fee",
                    "billed_amount",
                    "benefit_amount",
                    "remaining",
                    "points",
                    "process_amount",
                ] {
                    if raw_number(&bank[i], k).is_some() {
                        add(
                            &mut issues,
                            adj,
                            i,
                            k,
                            "동일 원본 행 반복으로 확정부분합에서 제외",
                        );
                    }
                }
            }
        }
    }
    // Any unknown contribution to a printed metric is visible individually.
    for c in &p.checks {
        let Some(metric) = c.metric.as_deref() else {
            continue;
        };
        let adj = metric.starts_with("adjustment_");
        let k = metric.strip_prefix("adjustment_").unwrap_or(metric);
        if k == "rows" || !known_metric(k) {
            continue;
        }
        let bank = if adj { &p.adjustments } else { &p.rows };
        if !check_month_scope_ok(c, bank) { continue; }
        for (i, r) in bank.iter().enumerate().filter(|(_, r)| matches_check(c, r)) {
            if strict_metric(p, r, k, adj).is_none() && !key_has(&issues, adj, i, k) {
                add(
                    &mut issues,
                    adj,
                    i,
                    k,
                    "원문 미판독 또는 합법적 공란의 근거 미확인",
                );
            }
        }
    }
    // A missing fee/principal makes the derived amount unverified as well.
    for (i, _) in p.rows.iter().enumerate() {
        if key_has(&issues, false, i, "fee") || key_has(&issues, false, i, "billed_principal") {
            add(
                &mut issues,
                false,
                i,
                "billed_amount",
                "원금 또는 수수료 미확정으로 계산값 확인 필요",
            );
        }
    }
    let mut checks = Vec::new();
    let mut proposed: BTreeMap<IssueKey, BTreeSet<i64>> = BTreeMap::new();
    for c in &p.checks {
        let mut ch = ReviewCheck {
            name: c.name.clone(),
            metric: c.metric.clone().unwrap_or_default(),
            printed: c.expected,
            printed_verified: c.printed_control_verified,
            known: None,
            delta: None,
            missing: None,
            scope_rows: None,
            known_rows: 0,
            passed: false,
        };
        if let Some(m) = c.metric.as_deref() {
            let adj = m.starts_with("adjustment_");
            let k = m.strip_prefix("adjustment_").unwrap_or(m);
            let bank = if adj { &p.adjustments } else { &p.rows };
            if known_metric(k) && check_month_scope_ok(c, bank) {
                let indices: Vec<_> = bank
                    .iter()
                    .enumerate()
                    .filter(|(_, r)| matches_check(c, r))
                    .map(|(i, _)| i)
                    .collect();
                let mut sum = 0i64;
                let mut unknown = Vec::new();
                let mut overflow = false;
                for i in &indices {
                    if let Some(v) = is_confirmed_metric(p, &bank[*i], *i, adj, k, &issues) {
                        ch.known_rows += 1;
                        match sum.checked_add(v) {
                            Some(n) => sum = n,
                            None => overflow = true,
                        }
                    } else {
                        unknown.push(*i);
                    }
                }
                ch.scope_rows = Some(indices.len());
                ch.missing = Some(unknown.len());
                if ch.known_rows > 0 && !overflow {
                    ch.known = Some(sum);
                    ch.delta = c.expected.and_then(|x| x.checked_sub(sum));
                }
                ch.passed = !overflow
                    && unknown.is_empty()
                    && ch.known.is_some()
                    && c.ok
                    && ch.known == ch.printed;
                if !overflow
                    && unknown.len() == 1
                    && candidate_scope_ok(p, c, adj, &indices, unknown[0], k, &issues)
                {
                    if let Some(v) = c
                        .expected
                        .and_then(|x| x.checked_sub(sum))
                        .filter(|v| (-MAX_SAFE_AMOUNT..=MAX_SAFE_AMOUNT).contains(v))
                    {
                        proposed
                            .entry(IssueKey {
                                adj,
                                index: unknown[0],
                                field: k.to_owned(),
                            })
                            .or_default()
                            .insert(v);
                    }
                }
            }
        }
        checks.push(ch);
    }
    let candidates = proposed
        .into_iter()
        .filter_map(|(k, vs)| {
            if vs.len() == 1 {
                Some((k, *vs.iter().next().unwrap()))
            } else {
                None
            }
        })
        .collect();
    let row_count = issues
        .keys()
        .map(|k| (k.adj, k.index))
        .collect::<BTreeSet<_>>()
        .len();
    let cell_count = issues
        .keys()
        .filter(|k| {
            if k.adj {
                ADJ_KEYS.contains(&k.field.as_str())
            } else {
                KEYS.contains(&k.field.as_str())
            }
        })
        .count();
    let issue_messages: BTreeSet<_> = issues.values().flatten().map(|s| s.as_str()).collect();
    let mut global: BTreeSet<String> = s
        .errors
        .iter()
        .filter(|e| {
            !issue_messages.contains(e.as_str())
                && !e.contains("원본 미확정 필드가 있습니다")
                && !e.ends_with("원본 필드 미확정")
        })
        .cloned()
        .collect();
    if p.rows.is_empty() {
        global
            .insert("확정된 거래행이 없어 거래표는 비어 있습니다. 원본 파일을 확인하세요.".into());
    }
    ReviewInfo {
        issues,
        globals: global.into_iter().collect(),
        checks,
        candidates,
        cell_count,
        row_count,
    }
}
pub(super) fn confirmed_total(p: &Parsed, k: &str, info: &ReviewInfo) -> Option<i64> {
    let mut sum = 0i64;
    let mut known = 0usize;
    for (i, r) in p.rows.iter().enumerate() {
        let primary = if r.billed_principal.is_some()
            || r.billed_amount.is_some()
            || independently_nonbilling(p, i)
        {
            &["billed_principal", "billed_amount"][..]
        } else {
            &["original_amount"][..]
        };
        // A declared but incomplete/mismatched printed control can still
        // show the confirmed portion of its scope. A wholly uncovered row
        // is not included in the confirmed document-level subtotal.
        if !p.checks.iter().any(|c| {
            c.metric.as_deref().is_some_and(|m| primary.contains(&m)) && check_month_scope_ok(c, &p.rows) && matches_check(c, r)
        }) {
            continue;
        }
        if k == "fee"
            && r.fee.is_some_and(|x| x != 0)
            && !p.checks.iter().any(|c| {
                matches!(c.metric.as_deref(), Some("fee" | "billed_amount")) && check_month_scope_ok(c, &p.rows) && matches_check(c, r)
            })
        {
            continue;
        }
        if let Some(v) = is_confirmed_metric(p, r, i, false, k, &info.issues) {
            sum = sum.checked_add(v)?;
            known += 1;
        }
    }
    (known > 0).then_some(sum)
}
pub(super) fn strict_required_issues(p: &Parsed) -> Vec<String> {
    let mut m = BTreeMap::new();
    let (proved_pages, _) = physical_evidence(p);
    let mixed_user_segments = hyundai_mixed_user_segments(p);
    for (i, r) in p.rows.iter().enumerate() {
        collect_row(p, &mut m, r, i, false, &proved_pages, &mixed_user_segments);
    }
    for (i, r) in p.adjustments.iter().enumerate() {
        collect_row(p, &mut m, r, i, true, &proved_pages, &mixed_user_segments);
    }
    // Any field evidence (including an explicit source-required missing cell)
    // must block normal export even when its global parser error was omitted.
    m.keys()
        .map(|k| {
            format!(
                "{} {}행 {} 원본 필드 미확정",
                if k.adj { "부가내역" } else { "거래" },
                k.index + 1,
                field_name(k)
            )
        })
        .collect()
}
fn text_cell(
    s: &mut Worksheet,
    row: u32,
    col: u16,
    value: &str,
    blank: bool,
    fmt: &Format,
) -> Result<(), rust_xlsxwriter::XlsxError> {
    if blank {
        s.write_blank(row, col, fmt)?;
    } else if !value.is_empty() {
        s.write_string(row, col, value)?;
    }
    Ok(())
}
fn money_cell(
    s: &mut Worksheet,
    row: u32,
    col: u16,
    value: Option<i64>,
    blank: bool,
    bad: &Format,
    won: &Format,
) -> Result<(), rust_xlsxwriter::XlsxError> {
    if blank {
        s.write_blank(row, col, bad)?;
    } else if let Some(n) = value.filter(|v| (-MAX_SAFE_AMOUNT..=MAX_SAFE_AMOUNT).contains(v)) {
        s.write_number_with_format(row, col, n as f64, won)?;
    }
    Ok(())
}
fn date_cell(
    s: &mut Worksheet,
    row: u32,
    col: u16,
    value: &Option<String>,
    blank: bool,
    bad: &Format,
    fmt: &Format,
) -> AnyResult<()> {
    if blank {
        s.write_blank(row, col, bad)?;
    } else if let Some((y, m, d)) = value.as_deref().and_then(date_parts) {
        s.write_datetime_with_format(row, col, ExcelDateTime::from_ymd(y, m, d)?, fmt)?;
    }
    Ok(())
}
// The only partial date display path is a physically bound Hyundai compact
// row, independently reread from the source crop. It remains an issue and can
// never satisfy the normal date validator or produce an Excel date serial.
fn hyundai_review_month_day(p: &Parsed, r: &Row, proved_pages: &BTreeSet<u32>) -> Option<String> {
    if p.issuer != "HYUNDAI" || r.date_source.is_some() || r.date_blank_eligible == Some(true) {
        return None;
    }
    let page = r.page?;
    let id = r.physical_row_id.as_deref()?;
    if !id.starts_with(&format!("{page}:compact:"))
        || !proved_pages.contains(&page)
        || !p.physical_required_pages.contains(&page)
        || p.physical_pages.iter().filter(|v| v.page == page && v.row_ids.iter().any(|s| s == id)).count() != 1
        || !r.field_issues.get("date").is_some_and(|v| !v.is_empty())
    {
        return None;
    }
    let md = r.printed_month_day.as_deref()?;
    let b = md.as_bytes();
    if b.len() != 5 || b[2] != b'/' || !b[..2].iter().chain(b[3..].iter()).all(u8::is_ascii_digit) {
        return None;
    }
    // Use a leap reference year only to validate month/day, never as output.
    let canonical = format!("2000-{}-{}", &md[..2], &md[3..]);
    date_parts(&canonical)?;
    if r.date.as_deref()? != format!("{}-{}", &md[..2], &md[3..]) { return None; }
    Some(md.to_owned())
}

fn with_provenance(r: &Row, date_bad: bool, period_bad: bool) -> String {
    let mut note = text(&r.note).replace(
        "청구월: 사용자 제공",
        "검산기준월: 사용자 제공 (원문 청구월 아님)",
    );
    let markers = [
        (
            r.date_source.as_deref() == Some("user"),
            "이용일 연도: 사용자 제공",
        ),
        (r.date_source.as_deref() == Some("scan"), "연도: 스캔 날짜 기준"),
        (
            r.period_source.as_deref() == Some("user"),
            "검산기준월: 사용자 제공 (원문 청구월 아님)",
        ),
        (
            r.date_source.as_deref() == Some("policy_period_end"),
            "이용일: 업무규칙(인쇄 일시불·할부 기간 말일)",
        ),
        (
            r.date_source.as_deref() == Some("policy_latest_printed"),
            "이용일: 업무규칙(동일 명세서·카드 원문 이용일 최댓값)",
        ),
    ];
    for (yes, t) in markers {
        let bad = if t.starts_with("검산기준월") {
            period_bad
        } else {
            date_bad
        };
        if bad {
            note = note.replace(t, "근거 미확정");
            continue;
        }
        if yes && !note.contains(t) {
            if !note.is_empty() {
                note.push_str(" / ");
            }
            note.push_str(t);
        }
    }
    append_month_provenance(&mut note, r);
    note
}
fn col_letter(col: usize) -> String {
    let mut n = col + 1;
    let mut s = String::new();
    while n > 0 {
        let r = (n - 1) % 26;
        s.insert(0, (b'A' + r as u8) as char);
        n = (n - 1) / 26;
    }
    s
}
fn field_name(k: &IssueKey) -> String {
    let (ks, hs): (&[&str], &[&str]) = if k.adj {
        (&ADJ_KEYS, &ADJ_HEADERS)
    } else {
        (&KEYS, &HEADERS)
    };
    ks.iter()
        .position(|s| *s == k.field)
        .map(|i| hs[i].to_owned())
        .unwrap_or_else(|| k.field.clone())
}
#[derive(Serialize)]
pub(super) struct ReviewSourceItem {
    item_id: String,
    excel_location: String,
    field: String,
    reason: String,
    page: Option<u32>,
    raw_merchant: Option<String>,
    issuer: Option<String>,
}
fn review_location(k: &IssueKey) -> String {
    let ks: &[&str] = if k.adj { &ADJ_KEYS } else { &KEYS };
    let sheet_name = if k.adj {
        "검토필요_별도조정"
    } else {
        "검토필요_거래내역"
    };
    ks.iter()
        .position(|v| *v == k.field)
        .map(|col| format!("{sheet_name}!{}{}", col_letter(col), k.index + 2))
        .unwrap_or_else(|| format!("{sheet_name} {}행", k.index + 2))
}
pub(super) fn source_items(p: &Parsed, info: &ReviewInfo) -> Vec<ReviewSourceItem> {
    let mut items = Vec::new();
    for (k, why) in &info.issues {
        let bank = if k.adj { &p.adjustments } else { &p.rows };
        let row = &bank[k.index];
        let page = row.page.filter(|n| {
            *n > 0
                && (*n as usize) <= p.source_page_count
                && p.covered_pages.contains(n)
                && !p.unread_pages.iter().any(|u| u.page == *n)
                && !p.excluded_pages.iter().any(|u| u.page == *n)
        });
        items.push(ReviewSourceItem {
            item_id: format!("{}:{}:{}", if k.adj { "a" } else { "t" }, k.index, k.field),
            excel_location: review_location(k),
            field: field_name(k),
            reason: why.join(" / "),
            page,
            raw_merchant: if k.field == "merchant" {
                row.raw_merchant.clone().filter(|v| !v.trim().is_empty())
            } else {
                None
            },
            issuer: Some(p.issuer.clone()),
        });
    }
    for (i, u) in p.unread_pages.iter().enumerate() {
        let page = Some(u.page).filter(|n| {
            *n > 0
                && (*n as usize) <= p.source_page_count
                && p.unread_pages.iter().filter(|v| v.page == *n).count() == 1
                && !p.covered_pages.contains(n)
                && !p.excluded_pages.iter().any(|v| v.page == *n)
        });
        items.push(ReviewSourceItem {
            item_id: format!("u:{i}"),
            excel_location: String::new(),
            field: "미판독 쪽".into(),
            reason: u.reason.clone(),
            page,
            raw_merchant: None,
            issuer: Some(p.issuer.clone()),
        });
    }
    for (i, why) in info.globals.iter().enumerate() {
        items.push(ReviewSourceItem {
            item_id: format!("g:{i}"),
            excel_location: String::new(),
            field: "문서 검토".into(),
            reason: why.clone(),
            page: None,
            raw_merchant: None,
            issuer: Some(p.issuer.clone()),
        });
    }
    items
}

fn review_global_source_row(message: &str) -> Option<(u32, u32)> {
    let mut words = message.split_whitespace();
    let page: u32 = words.next()?.strip_suffix("쪽")?.parse().ok()?;
    let row: u32 = words.next()?.trim_end_matches(':').strip_suffix("행")?.parse().ok()?;
    (page > 0 && row > 0).then_some((page, row))
}

pub(super) fn write_review(
    p: &Parsed,
    path: &Path,
    s: &Summary,
    info: &ReviewInfo,
) -> AnyResult<()> {
    if path.exists() {
        return Err("출력 파일이 이미 있습니다. 다른 이름을 선택하세요.".into());
    }
    let mut w = Workbook::new();
    let head = Format::new()
        .set_bold()
        .set_font_color("#FFFFFF")
        .set_background_color("#A33A21");
    let issue_fmt = Format::new().set_background_color("#FFF2CC");
    let won = Format::new().set_num_format("#,##0;[Red]-#,##0;0");
    let date_fmt = Format::new().set_num_format("yyyy-mm-dd");
    let sheet = w.add_worksheet();
    sheet.set_name("검토필요_거래내역")?;
    for (i, h) in HEADERS.iter().enumerate() {
        sheet.write_string_with_format(0, i as u16, *h, &head)?;
        sheet.set_column_width(
            i as u16,
            match i {
                3 => 38,
                8 => 45,
                1 | 4 => 22,
                2 | 9 => 15,
                _ => 16,
            },
        )?;
    }
    sheet.set_freeze_panes(1, 0)?;
    let (proved_date_pages, _) = physical_evidence(p);
    for (i, r) in p.rows.iter().enumerate() {
        let at = (i + 1) as u32;
        let b = |k: &str| key_has(&info.issues, false, i, k);
        sheet.write_string(at, 0, issuer_name(&p.issuer).unwrap_or("미확인"))?;
        text_cell(sheet, at, 1, &masked(text(&r.card)), b("card"), &issue_fmt)?;
        if b("date") {
            if let Some(md) = hyundai_review_month_day(p, r, &proved_date_pages) {
                sheet.write_string_with_format(at, 2, md, &issue_fmt)?;
            } else {
                date_cell(sheet, at, 2, &r.date, true, &issue_fmt, &date_fmt)?;
            }
        } else {
            date_cell(sheet, at, 2, &r.date, false, &issue_fmt, &date_fmt)?;
        }
        text_cell(sheet, at, 3, text(&r.merchant), b("merchant"), &issue_fmt)?;
        text_cell(
            sheet,
            at,
            4,
            text(&r.approval_no),
            b("approval_no"),
            &issue_fmt,
        )?;
        let cancel = if r.cancel.is_some() {
            shown(&r.cancel)
        } else if text(&r.kind).contains("취소") || text(&r.kind).eq_ignore_ascii_case("cancel") {
            "Y".into()
        } else {
            String::new()
        };
        text_cell(sheet, at, 6, &cancel, b("cancel"), &issue_fmt)?;
        text_cell(
            sheet,
            at,
            7,
            &if r.installment_months.is_some() {
                shown(&r.installment_months)
            } else {
                shown(&r.installment)
            },
            b("installment_months"),
            &issue_fmt,
        )?;
        let mut note = with_provenance(r, b("date"), b("statement_month"));
        if let Some(day)=independently_installment_month_day(p,r).filter(|_|r.date.is_none()) {
            if !note.is_empty(){note.push_str(" / ");}
            note.push_str(&format!("원문 이용일 {day}, 연도 미확인"));
        }
        let count = info
            .issues
            .keys()
            .filter(|k| !k.adj && k.index == i)
            .count();
        if count > 0 {
            if !note.is_empty() {
                note.push_str(" / ");
            }
            note.push_str(&format!("검토필요 {count}항목"));
        }
        text_cell(sheet, at, 8, &note, b("note"), &issue_fmt)?;
        text_cell(
            sheet,
            at,
            9,
            explicit_billing_month(r).unwrap_or(""),
            b("statement_month"),
            &issue_fmt,
        )?;
        text_cell(
            sheet,
            at,
            10,
            &shown(&r.installment_round),
            b("installment_round"),
            &issue_fmt,
        )?;
        text_cell(
            sheet,
            at,
            15,
            text(&r.benefit_type),
            b("benefit_type"),
            &issue_fmt,
        )?;
        text_cell(
            sheet,
            at,
            17,
            text(&r.foreign_currency),
            b("foreign_currency"),
            &issue_fmt,
        )?;
        text_cell(
            sheet,
            at,
            18,
            &shown(&r.foreign_amount),
            b("foreign_amount"),
            &issue_fmt,
        )?;
        text_cell(sheet, at, 20, text(&r.kind), b("type"), &issue_fmt)?;
        for (col, k, v) in [
            (5, "original_amount", r.original_amount),
            (11, "billed_principal", r.billed_principal),
            (12, "fee", r.fee),
            (13, "billed_amount", r.billed_amount),
            (14, "remaining", r.remaining),
            (16, "benefit_amount", r.benefit_amount),
            (19, "points", r.points),
        ] {
            money_cell(sheet, at, col, v, b(k), &issue_fmt, &won)?;
        }
    }
    if !p.rows.is_empty() {
        sheet.autofilter(0, 0, p.rows.len() as u32, HEADERS.len() as u16 - 1)?;
    }
    if !p.adjustments.is_empty() {
        let a = w.add_worksheet();
        a.set_name("검토필요_별도조정")?;
        for (i, h) in ADJ_HEADERS.iter().enumerate() {
            a.write_string_with_format(0, i as u16, *h, &head)?;
            a.set_column_width(i as u16, if i == 2 { 38 } else { 24 })?;
        }
        for (i, r) in p.adjustments.iter().enumerate() {
            let at = (i + 1) as u32;
            let b = |k: &str| key_has(&info.issues, true, i, k);
            if let Some(page) = r.page {
                a.write_number(at, 0, page as f64)?;
            }
            date_cell(a, at, 1, &r.date, b("date"), &issue_fmt, &date_fmt)?;
            text_cell(a, at, 2, text(&r.merchant), b("merchant"), &issue_fmt)?;
            money_cell(
                a,
                at,
                3,
                r.original_amount,
                b("original_amount"),
                &issue_fmt,
                &won,
            )?;
            date_cell(
                a,
                at,
                4,
                &r.process_date,
                b("process_date"),
                &issue_fmt,
                &date_fmt,
            )?;
            money_cell(
                a,
                at,
                5,
                r.process_amount.or(r.billed_amount),
                b("process_amount"),
                &issue_fmt,
                &won,
            )?;
            text_cell(
                a,
                at,
                6,
                text(&r.process_result),
                b("process_result"),
                &issue_fmt,
            )?;
            text_cell(a, at, 7, text(&r.location), b("location"), &issue_fmt)?;
            text_cell(a, at, 8, text(&r.note), b("note"), &issue_fmt)?;
        }
        a.set_freeze_panes(1, 0)?;
    }
    let r = w.add_worksheet();
    r.set_name("검토필요")?;
    for (i, width) in [19, 22, 25, 24, 75, 24, 21].iter().enumerate() {
        r.set_column_width(i as u16, *width)?;
    }
    r.write_string_with_format(0, 0, "변환 당시 검토필요 — 정상 검산완료 아님", &head)?;
    r.write_string(
        1,
        0,
        format!(
            "상세 {}행 / 표시된 미확정 {}셀 / 영향 {}행 / 원본 {}쪽 중 미확정 {}쪽",
            p.rows.len(),
            info.cell_count,
            info.row_count,
            p.source_page_count,
            p.unread_pages.len()
        ),
    )?;
    r.write_string(2,0,"노란색 빈칸은 원문 미확정이며 0원이 아닙니다. 역산값은 참고만; Excel 위치는 최초 저장 기준입니다.")?;
    let mut y = 4u32;
    for (i, h) in [
        "구분",
        "Excel 위치",
        "원본 위치",
        "미확정 항목",
        "사유",
        "참고 역산값(원문 미확정)",
        "상태",
    ]
    .iter()
    .enumerate()
    {
        r.write_string_with_format(y, i as u16, *h, &head)?;
    }
    y += 1;
    let mut link_count = 0u32;
    // Keep the first issue visible when a reviewer chooses to collapse a
    // transaction group. The workbook opens fully expanded.
    r.group_symbols_above(true);
    let mut issue_group: Option<((bool, usize), u32)> = None;
    for (k, why) in &info.issues {
        let id = (k.adj, k.index);
        if issue_group.is_none_or(|(old, _)| old != id) {
            if let Some((_, start)) = issue_group {
                if y > start + 1 {
                    r.group_rows(start + 1, y - 1)?;
                }
            }
            issue_group = Some((id, y));
        }
        let bank = if k.adj { &p.adjustments } else { &p.rows };
        let row = &bank[k.index];
        let loc = review_location(k);
        r.write_string(y, 0, if k.adj { "별도조정" } else { "거래" })?;
        // Only fixed in-workbook sheet/coordinates, never a PDF path or URL.
        if let Some((sheet, cell)) = loc.rsplit_once('!').filter(|_| link_count < 60_000) {
            r.write_url_with_text(y, 1, format!("internal:'{sheet}'!{cell}").as_str(), &loc)?;
            link_count += 1;
        } else {
            r.write_string(y, 1, loc)?;
        }
        r.write_string(
            y,
            2,
            row.source
                .clone()
                .unwrap_or_else(|| format!("{}쪽", row.page.unwrap_or(0))),
        )?;
        r.write_string(y, 3, field_name(k))?;
        r.write_string(y, 4, why.join(" / "))?;
        if let Some(v) = info.candidates.get(k) {
            r.write_number_with_format(y, 5, *v as f64, &won)?;
            r.write_string(y, 6, "산술 참고 — 미확정")?;
        } else {
            r.write_string(y, 6, "원문 미확정")?;
        }
        y += 1;
    }
    if let Some((_, start)) = issue_group {
        if y > start + 1 {
            r.group_rows(start + 1, y - 1)?;
        }
    }
    // Global messages already have a deterministic order. Group only contiguous
    // messages with an explicit page/row prefix; never infer a source position.
    let mut global_group: Option<((u32, u32), u32)> = None;
    for msg in &info.globals {
        let source = review_global_source_row(msg);
        if global_group.map(|(id, _)| id) != source {
            if let Some((_, start)) = global_group {
                if y > start + 1 {
                    r.group_rows(start + 1, y - 1)?;
                }
            }
            global_group = source.map(|id| (id, y));
        }
        r.write_string(y, 0, "문서 검토")?;
        r.write_string(y, 4, msg)?;
        r.write_string(y, 6, "정상 아님")?;
        y += 1;
    }
    if let Some((_, start)) = global_group {
        if y > start + 1 {
            r.group_rows(start + 1, y - 1)?;
        }
    }
    y += 2;
    for (i, h) in [
        "원문 검산 항목",
        "인쇄값 판독 후보",
        "확정합(부분합)",
        "차액(인쇄−확정합)",
        "미확정 개수",
        "검산 범위 행수",
        "상태",
    ]
    .iter()
    .enumerate()
    {
        r.write_string_with_format(y, i as u16, *h, &head)?;
    }
    y += 1;
    for c in &info.checks {
        r.write_string(y, 0, &c.name)?;
        for (col, val) in [(1, c.printed), (2, c.known), (3, c.delta)] {
            if let Some(v) = val.filter(|x| (-MAX_SAFE_AMOUNT..=MAX_SAFE_AMOUNT).contains(x)) {
                r.write_number_with_format(y, col, v as f64, &won)?;
            }
        }
        if let Some(m) = c.missing {
            r.write_number(y, 4, m as f64)?;
        }
        if let Some(n) = c.scope_rows {
            r.write_number(y, 5, n as f64)?;
        }
        let mut status = if c.metric.is_empty() {
            "범위/의미 재산출 미확인".into()
        } else if c.missing.unwrap_or(0) > 0 {
            format!("미완료 — {}건 미확정", c.missing.unwrap())
        } else if c.passed {
            "이 항목 수치 일치 — 파일은 검토필요".into()
        } else {
            "불일치/근거 미확인".into()
        };
        if c.printed.is_some() && !c.printed_verified {
            status.push_str(" / 인쇄값 재확인");
        }
        r.write_string(y, 6, status)?;
        y += 1;
    }
    if s.errors.is_empty() {
        return Err("정상 파일을 검토필요로 저장하려는 요청 오류".into());
    }
    let parent = path
        .parent()
        .filter(|x| !x.as_os_str().is_empty())
        .unwrap_or(Path::new("."));
    let bytes = w.save_to_buffer()?;
    let mut tmp = tempfile::NamedTempFile::new_in(parent)?;
    tmp.write_all(&bytes)?;
    tmp.as_file().sync_all()?;
    tmp.persist_noclobber(path)?;
    Ok(())
}

#[cfg(test)]
mod review_tests {
    use super::*;
    fn fixture() -> Parsed {
        serde_json::from_value(serde_json::json!({
            "schema":1,"issuer":"NH","layout":"가상","source_page_count":1,"covered_pages":[1],"physical_required_pages":[1],"physical_pages":[{"page":1,"row_ids":["p1:row1","p1:row2"]}],
            "rows":[
             {"page":1,"statement_month":"2032-05","statement_scope":"s1","card":"0001","source":"fake1","physical_row_id":"p1:row1","statement_month_basis":"printed_statement","printed_statement_month":"2032-05","date":"2032-05-01","merchant":"가상업체A","original_amount":1000,"billed_principal":1000,"fee":20,"billed_amount":1020,"confirmed_fields":["fee"]},
             {"page":1,"statement_month":"2032-05","statement_scope":"s1","card":"0001","source":"fake2","physical_row_id":"p1:row2","statement_month_basis":"printed_statement","printed_statement_month":"2032-05","date":"2032-05-02","merchant":"가상업체B","original_amount":2000,"billed_principal":2000,"fee":null,"billed_amount":null,"field_issues":{"fee":["가상 수수료 미판독"]},"arithmetic_candidate_fields":["fee"]}],
            "checks":[{"name":"count","expected":2,"actual":2,"ok":true,"metric":"rows","page":1,"statement_month":"2032-05","statement_scope":"s1","card":"0001","printed_control_verified":true},
              {"name":"fee","expected":30,"actual":null,"ok":false,"metric":"fee","page":1,"statement_month":"2032-05","statement_scope":"s1","card":"0001","printed_control_verified":true,"candidate_scope_verified":true,"count_control_name":"count"},
              {"name":"principal","expected":3000,"actual":3000,"ok":true,"metric":"billed_principal","page":1}] })).unwrap()
    }
    #[test]
    fn hyundai_partial_date_is_review_only_and_physically_bound() {
        let mut p = fixture();
        p.issuer = "HYUNDAI".into();
        p.rows[0].date = Some("02-29".into());
        p.rows[0].printed_month_day = Some("02/29".into());
        p.rows[0].date_source = None;
        p.rows[0].physical_row_id = Some("1:compact:1".into());
        p.physical_pages[0].row_ids[0] = "1:compact:1".into();
        p.rows[0].field_issues.insert("date".into(), vec!["year unresolved".into()]);
        let (proved, _) = physical_evidence(&p);
        assert_eq!(hyundai_review_month_day(&p, &p.rows[0], &proved).as_deref(), Some("02/29"));
        assert!(!validate(&p).errors.is_empty());
        for value in ["02/30", "2/29", "2032-02-29", "02/29=1", "０２/２９"] {
            p.rows[0].printed_month_day = Some(value.into());
            assert!(hyundai_review_month_day(&p, &p.rows[0], &proved).is_none());
        }
        p.rows[0].printed_month_day = Some("02/29".into());
        p.rows[0].date_source = Some("printed".into());
        assert!(hyundai_review_month_day(&p, &p.rows[0], &proved).is_none());
        p.rows[0].date_source = None;
        p.rows[0].field_issues.remove("date");
        assert!(hyundai_review_month_day(&p, &p.rows[0], &proved).is_none());
        p.rows[0].field_issues.insert("date".into(), vec!["year unresolved".into()]);
        p.rows[1].physical_row_id = p.rows[0].physical_row_id.clone();
        let (bad_pages, _) = physical_evidence(&p);
        assert!(hyundai_review_month_day(&p, &p.rows[0], &bad_pages).is_none());
        p.rows[1].physical_row_id = Some("p1:row2".into());
        p.physical_pages[0].row_ids.push("1:compact:1".into());
        let (bad_pages, _) = physical_evidence(&p);
        assert!(hyundai_review_month_day(&p, &p.rows[0], &bad_pages).is_none());
    }

    #[test]
    fn unique_arithmetic_candidate_is_not_a_value() {
        let p = fixture();
        let s = validate(&p);
        assert!(!s.errors.is_empty());
        let i = build_review(&p, &s);
        assert_eq!(i.candidates.len(), 1);
        assert_eq!(*i.candidates.values().next().unwrap(), 10);
        assert_eq!(p.rows[1].fee, None);
        assert_eq!(confirmed_total(&p, "fee", &i), Some(20));
    }
    #[test]
    fn missing_required_marker_never_arithmetic_candidate() {
        let mut p = fixture();
        assert_eq!(build_review(&p, &validate(&p)).candidates.len(), 1);
        p.physical_required_pages.clear();
        assert!(!physical_evidence_errors(&p).is_empty());
        let i = build_review(&p, &validate(&p));
        assert!(i.candidates.is_empty());
        assert_eq!(confirmed_total(&p, "fee", &i), None);
    }
    #[test]
    fn covered_unread_overlap_never_confirmed_partial_sum() {
        let mut p = fixture();
        p.unread_pages.push(Exclusion {
            page: 1,
            reason: "synthetic overlap".into(),
        });
        let i = build_review(&p, &validate(&p));
        assert!(i.candidates.is_empty());
        assert_eq!(confirmed_total(&p, "fee", &i), None);
        assert!(key_has(&i.issues, false, 0, "source"));
        p.unread_pages.clear();
        p.source_page_count = 2;
        p.unread_pages.push(Exclusion {
            page: 2,
            reason: "synthetic missing other page".into(),
        });
        let i = build_review(&p, &validate(&p));
        assert!(i.candidates.is_empty());
        assert_eq!(confirmed_total(&p, "fee", &i), Some(20));
    }
    #[test]
    fn missing_original_row_inventory_never_arithmetic_candidate() {
        let mut p = fixture();
        p.physical_pages.clear();
        for r in &mut p.rows {
            r.physical_row_id = None;
        }
        assert!(build_review(&p, &validate(&p)).candidates.is_empty());
    }
    #[test]
    fn multiple_unknown_and_scope_conflict_never_candidate() {
        let mut p = fixture();
        p.rows[0].fee = None;
        let s = validate(&p);
        assert!(build_review(&p, &s).candidates.is_empty());
        let mut p = fixture();
        p.rows[0].card = Some("0002".into());
        let s = validate(&p);
        assert!(build_review(&p, &s).candidates.is_empty());
        let mut p = fixture();
        p.checks[1].printed_control_verified = false;
        let s = validate(&p);
        assert!(build_review(&p, &s).candidates.is_empty());
    }
    #[test]
    fn none_is_not_zero_and_original_blank_is_explicit() {
        let mut p = fixture();
        p.rows[1].field_issues.clear();
        p.errors.clear();
        p.rows[1].fee = None;
        p.rows[1].billed_amount = Some(2000);
        p.checks[1].expected = Some(20);
        p.checks[1].actual = Some(20);
        p.checks[1].ok = true;
        assert_eq!(strict_metric(&p, &p.rows[1], "fee", false), None);
        assert!(!validate(&p).errors.is_empty());
        p.issuer = "SHINHAN".into();
        p.rows[1].confirmed_blank_fields.push("fee".into());
        assert_eq!(strict_metric(&p, &p.rows[1], "fee", false), Some(0));
        assert!(validate(&p).errors.is_empty(), "{:?}", validate(&p).errors);
    }
    #[test]
    fn conflicting_charge_does_not_display_three_confirmed_values() {
        let mut p = fixture();
        p.rows[0].billed_amount = Some(1030);
        p.rows[0].confirmed_fields.clear();
        let s = validate(&p);
        assert!(!s.errors.is_empty());
        let i = build_review(&p, &s);
        for k in CHARGE_FIELDS {
            assert!(key_has(&i.issues, false, 0, k));
        }
        assert_eq!(confirmed_total(&p, "billed_principal", &i), Some(2000));
        p.rows[0].confirmed_fields = vec!["billed_principal".into(), "fee".into()];
        let i = build_review(&p, &validate(&p));
        assert!(!key_has(&i.issues, false, 0, "billed_principal"));
        assert!(key_has(&i.issues, false, 0, "billed_amount"));
    }
    #[test]
    fn repeated_physical_source_is_not_two_confirmed_rows() {
        let mut p = fixture();
        p.rows[1].source = p.rows[0].source.clone();
        let s = validate(&p);
        let i = build_review(&p, &s);
        assert!(i.candidates.is_empty());
        assert!(key_has(&i.issues, false, 0, "source") && key_has(&i.issues, false, 1, "source"));
        assert_eq!(confirmed_total(&p, "original_amount", &i), None);
        assert_eq!(i.checks[0].known, None);
        assert_eq!(i.checks[0].missing, Some(2));
        p.rows[1].source = Some("different".into());
        p.rows[1].original_amount = p.rows[0].original_amount;
        let i = build_review(&p, &validate(&p));
        assert_eq!(confirmed_total(&p, "original_amount", &i), Some(2000));
    }
    #[test]
    fn unread_page_is_not_a_legitimate_exclusion() {
        let mut p = fixture();
        p.source_page_count = 2;
        p.unread_pages.push(Exclusion {
            page: 2,
            reason: "가상 인식 실패".into(),
        });
        let s = validate(&p);
        assert!(!s.errors.is_empty());
        assert_eq!(s.unread_pages, 1);
        assert!(!full_page_scope(&p));
        assert!(build_review(&p, &s).candidates.is_empty());
        p.unread_pages.clear();
        p.excluded_pages.push(Exclusion {
            page: 2,
            reason: "가상 안내 페이지".into(),
        });
        assert!(full_page_scope(&p));
    }
    #[test]
    fn mandatory_row_proof_missing_is_not_normal() {
        let mut p = fixture();
        p.physical_required_pages = vec![1];
        assert!(physical_evidence_errors(&p).is_empty());
        p.physical_pages.clear();
        for r in &mut p.rows {
            r.physical_row_id = None;
        }
        assert!(!physical_evidence_errors(&p).is_empty());
        assert!(build_review(&p, &validate(&p)).candidates.is_empty());
    }
    #[test]
    fn independent_row_inventory_catches_postparser_drop_and_copy() {
        let mut p = fixture();
        p.rows[0].physical_row_id = Some("page1:row1".into());
        p.rows[1].physical_row_id = Some("page1:row2".into());
        p.physical_pages = vec![PhysicalPage {
            page: 1,
            row_ids: vec!["page1:row1".into(), "page1:row2".into()],
            ..Default::default()
        }];
        assert!(physical_evidence_errors(&p).is_empty());
        p.rows[1].physical_row_id = p.rows[0].physical_row_id.clone();
        assert!(!physical_evidence_errors(&p).is_empty());
        assert!(build_review(&p, &validate(&p)).candidates.is_empty());
        p.rows.pop();
        assert!(!physical_evidence_errors(&p).is_empty());
        p.physical_pages.clear();
        assert!(!physical_evidence_errors(&p).is_empty());
    }
    #[test]
    fn review_outline_only_groups_explicit_source_rows() {
        assert_eq!(review_global_source_row("2쪽 13행: issue"), Some((2, 13)));
        assert_eq!(review_global_source_row("10쪽 1행 issue"), Some((10, 1)));
        for bad in ["2쪽 issue", "0쪽 1행", "1쪽 0행", "1쪽 2행x", "issue"] {
            assert_eq!(review_global_source_row(bad), None);
        }
    }

    #[test]
    fn review_preserves_existing_file() {
        let p = fixture();
        let s = validate(&p);
        let i = build_review(&p, &s);
        let d = tempfile::tempdir().unwrap();
        let f = d.path().join("fake.xlsx");
        write_review(&p, &f, &s, &i).unwrap();
        let before = fs::read(&f).unwrap();
        assert!(write_review(&p, &f, &s, &i).is_err());
        assert_eq!(fs::read(&f).unwrap(), before);
    }
}
