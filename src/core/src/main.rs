mod review;
use rust_xlsxwriter::{ExcelDateTime, Format, Workbook};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::{
    collections::BTreeSet,
    env, fs,
    io::Write,
    path::{Path, PathBuf},
    process::ExitCode,
};
type AnyResult<T> = Result<T, Box<dyn std::error::Error>>;
#[derive(Debug, Default, Deserialize)]
#[serde(default)]
struct Row {
    page: Option<u32>,
    // statement_month remains the internal financial scope month.
    statement_month: Option<String>,
    statement_month_basis: Option<String>,
    printed_statement_month: Option<String>,
    payment_month: Option<String>,
    usage_period_end_month: Option<String>,
    date: Option<String>,
    merchant: Option<String>,
    raw_merchant: Option<String>,
    original_amount: Option<i64>,
    billed_principal: Option<i64>,
    fee: Option<i64>,
    billed_amount: Option<i64>,
    installment: Option<Value>,
    #[serde(rename = "type")]
    kind: Option<String>,
    card: Option<String>,
    approval_no: Option<String>,
    cancel: Option<Value>,
    installment_months: Option<Value>,
    installment_round: Option<Value>,
    note: Option<String>,
    remaining: Option<i64>,
    benefit_amount: Option<i64>,
    benefit_type: Option<String>,
    foreign_amount: Option<Value>,
    foreign_currency: Option<String>,
    points: Option<i64>,
    process_date: Option<String>,
    process_amount: Option<i64>,
    process_result: Option<String>,
    location: Option<String>,
    source: Option<String>,
    physical_row_id: Option<String>,
    date_source: Option<String>,
    // Review-only printed MM/DD; never a complete or approved transaction date.
    printed_month_day: Option<String>,
    installment_date_evidence: Option<InstallmentDateEvidence>,
    period_source: Option<String>,
    segment_start_page: Option<u32>,
    date_blank_eligible: Option<bool>,
    date_blank_verified: Option<bool>,
    date_blank_evidence: Option<String>,
    statement_scope: Option<String>,
    statement_card_verified: Option<bool>,
    period_end: Option<String>,
    period_start: Option<String>,
    period_end_source: Option<String>,
    date_role: Option<String>,
    original_date: Option<String>,
    source_date: Option<String>,
    policy_evidence_date: Option<String>,
    ancillary_nonbilling_verified: Option<bool>,
    linked_source: Option<String>,
    field_issues: std::collections::BTreeMap<String, Vec<String>>,
    confirmed_blank_fields: Vec<String>,
    confirmed_fields: Vec<String>,
    arithmetic_candidate_fields: Vec<String>,
}
#[derive(Debug, Default, Deserialize)]
#[serde(default)]
struct InstallmentDateEvidence {
    primary: String,
    reread: String,
    installment_primary: String,
    installment_reread: String,
    primary_score: f64,
    reread_score: f64,
    installment_primary_score: f64,
    installment_reread_score: f64,
    start: String,
    end: String,
    page: u32,
    row_id: String,
    source: String,
}

#[derive(Debug, Default, Deserialize)]
#[serde(default)]
struct Check {
    name: String,
    expected: Option<i64>,
    actual: Option<i64>,
    ok: bool,
    metric: Option<String>,
    statement_month: Option<String>,
    page: Option<u32>,
    statement_scope: Option<String>,
    card: Option<String>,
    printed_control_verified: bool,
    candidate_scope_verified: bool,
    count_control_name: Option<String>,
}
#[derive(Debug, Default, Deserialize)]
#[serde(default)]
struct Exclusion {
    page: u32,
    reason: String,
}
#[derive(Debug, Default, Deserialize)]
#[serde(default)]
struct VerifiedSegment {
    start_page: u32,
    statement_month: String,
    // None: the statement crosses a year, so every row takes its own.
    transaction_year: Option<u16>,
    attestation: bool,
}
#[derive(Debug, Default, Deserialize)]
#[serde(default)]
struct PhysicalPage {
    page: u32,
    row_ids: Vec<String>,
    adjustment_row_ids: Vec<String>,
}
#[derive(Debug, Default, Deserialize)]
#[serde(default)]
struct Parsed {
    schema: u32,
    issuer: String,
    layout: String,
    source_page_count: usize,
    rows: Vec<Row>,
    adjustments: Vec<Row>,
    checks: Vec<Check>,
    warnings: Vec<String>,
    errors: Vec<String>,
    covered_pages: Vec<u32>,
    excluded_pages: Vec<Exclusion>,
    unread_pages: Vec<Exclusion>,
    physical_pages: Vec<PhysicalPage>,
    physical_required_pages: Vec<u32>,
    verified_segments: Vec<VerifiedSegment>,
    scan_date: Option<String>,
}
#[derive(Serialize)]
struct Summary {
    status: String,
    issuer: String,
    layout: String,
    source_pages: usize,
    rows: usize,
    checks: usize,
    passed_checks: usize,
    warnings: Vec<String>,
    errors: Vec<String>,
    output: Option<String>,
    original_amount_total: Option<i64>,
    billed_principal_total: Option<i64>,
    fee_total: Option<i64>,
    billed_amount_total: Option<i64>,
    adjustments: usize,
    recomputed_checks: usize,
    user_supplied_period_rows: usize,
    policy_date_rows: usize,
    installment_year_unknown_rows: usize,
    review_saved: bool,
    #[serde(skip_serializing_if = "Vec::is_empty")]
    review_source_items: Vec<review::ReviewSourceItem>,
    review_unknown_cells: usize,
    review_affected_rows: usize,
    review_candidate_count: usize,
    review_totals_partial: bool,
    unread_pages: usize,
}
const MAX_SAFE_AMOUNT: i64 = 9_007_199_254_740_991;
const HEADERS: [&str; 21] = [
    "카드사",
    "카드번호(마스킹)",
    "이용일",
    "가맹점명",
    "승인번호",
    "이용금액",
    "취소 여부",
    "할부개월",
    "적요",
    "청구월",
    "할부회차",
    "당월 결제원금",
    "당월 수수료",
    "당월 결제금액",
    "결제 후 잔액",
    "혜택 구분",
    "혜택금액",
    "외화 통화",
    "외화 이용금액",
    "적립포인트",
    "거래 구분",
];
fn issuer_name(s: &str) -> Option<&'static str> {
    Some(match s {
        "NH" => "농협",
        "SHINHAN" => "신한",
        "HYUNDAI" => "현대",
        "SAMSUNG" => "삼성",
        "KB" => "국민",
        _ => return None,
    })
}
fn date_parts(s: &str) -> Option<(u16, u8, u8)> {
    let s = s.trim().replace('.', "-").replace('/', "-");
    let p: Vec<_> = s.split('-').collect();
    if p.len() != 3 || p[0].len() != 4 {
        return None;
    }
    let (y, m, d) = (p[0].parse().ok()?, p[1].parse().ok()?, p[2].parse().ok()?);
    let leap = y % 4 == 0 && (y % 100 != 0 || y % 400 == 0);
    let max = match m {
        1 | 3 | 5 | 7 | 8 | 10 | 12 => 31,
        4 | 6 | 9 | 11 => 30,
        2 => {
            if leap {
                29
            } else {
                28
            }
        }
        _ => 0,
    };
    if !(1900..=2100).contains(&y) || d == 0 || d > max || ExcelDateTime::from_ymd(y, m, d).is_err()
    {
        return None;
    }
    Some((y, m, d))
}
fn partial_date(s: &str) -> bool {
    let s = s.trim().replace('.', "-").replace('/', "-");
    let p: Vec<_> = s.split('-').collect();
    if p.len() != 2 {
        return false;
    }
    let m = p[0].parse::<u8>();
    let d = p[1].parse::<u8>();
    m.ok()
        .zip(d.ok())
        .is_some_and(|(m, d)| ExcelDateTime::from_ymd(2000, m, d).is_ok())
}
// A segment attestation is not a license to apply one year across a
// statement-month boundary. Inspect original partial dates, and independently
// recover the month from an already-expanded user date when necessary.
fn hyundai_mixed_user_segments(p: &Parsed) -> BTreeSet<u32> {
    let mut mixed = BTreeSet::new();
    if p.issuer != "HYUNDAI" { return mixed; }
    let mut sides = std::collections::BTreeMap::<u32, (u8, bool, bool)>::new();
    for c in &p.verified_segments {
        if c.attestation && is_month(&c.statement_month) {
            if c.transaction_year.is_none() { continue; }
            if let Ok(month) = c.statement_month[5..].parse::<u8>() {
                sides.insert(c.start_page, (month, false, false));
            }
        }
    }
    let partial_month = |v: &str| -> Option<u8> {
        if !partial_date(v) { return None; }
        let canonical = v.trim().replace(['.', '/'], "-");
        canonical.split_once('-')?.0.parse().ok()
    };
    for r in &p.rows {
        let Some((month, after, through)) = r.segment_start_page.and_then(|s| sides.get_mut(&s)) else {
            continue;
        };
        for m in [
            r.source_date.as_deref().and_then(partial_month),
            r.date.as_deref().and_then(|v| {
                if r.date_source.as_deref() == Some("user") {
                    date_parts(v).map(|(_, m, _)| m).or_else(|| partial_month(v))
                } else { partial_month(v) }
            }),
        ].into_iter().flatten() {
            if m > *month { *after = true; } else { *through = true; }
        }
    }
    for (start, (_, after, through)) in sides {
        if after && through { mixed.insert(start); }
    }
    mixed
}

// Independently check, but never synthesize, the user-supplied date.
// Pick the most recent valid MM/DD on or before the statement month end.
fn hyundai_user_date_is_most_recent(r: &Row, c: &VerifiedSegment) -> bool {
    if !is_month(&c.statement_month) { return false; }
    let Some(actual) = r.date.as_deref().and_then(date_parts) else { return false; };
    let Some(source) = r.source_date.as_deref() else { return false; };
    if !partial_date(source) { return false; }
    let normalized = source.trim().replace(['.', '/'], "-");
    let Some((m, d)) = normalized.split_once('-') else { return false; };
    if m.parse::<u8>().ok() != Some(actual.1) || d.parse::<u8>().ok() != Some(actual.2) { return false; }
    let Ok(year) = c.statement_month[..4].parse::<u16>() else { return false; };
    let Ok(month) = c.statement_month[5..].parse::<u8>() else { return false; };
    // In the billing month's own month, date_parts checks the actual day
    // count including leap years. Earlier valid months are also before end.
    for candidate_year in (1900..=year).rev() {
        let candidate = (candidate_year, actual.1, actual.2);
        if candidate_year == year && actual.1 > month { continue; }
        let canonical = format!("{candidate_year:04}-{:02}-{:02}", actual.1, actual.2);
        if date_parts(&canonical).is_some() {
            return actual == candidate && c.transaction_year.is_none_or(|y| actual.0 == y);
        }
    }
    false
}

// A year taken from the scan day must keep its statement together within
// weeks and place it in the last year before the scan. 31-day months suffice.
fn scan_date_holds(p: &Parsed, r: &Row) -> bool {
    let days = |v: (u16, u8, u8)| (v.0 as i32 * 12 + v.1 as i32) * 31 + v.2 as i32;
    let full = |v: &Option<String>| v.as_deref().and_then(date_parts).map(days);
    let (Some(scan), Some(own), Some(source)) = (full(&p.scan_date), full(&r.date), r.source_date.as_deref()) else {
        return false;
    };
    if !partial_date(source) || !r.date.as_deref().is_some_and(|d| d[5..] == source.replace(['.', '/'], "-")) {
        return false;
    }
    let peers = p.rows.iter()
        .filter(|x| x.date_source.as_deref() == Some("scan") && x.statement_scope == r.statement_scope)
        .filter_map(|x| full(&x.date));
    let (low, high) = peers.fold((own, own), |(a, b), v| (a.min(v), b.max(v)));
    high <= scan && scan - high < 372 + 80 && high - low <= 80
}

fn is_month(s: &str) -> bool {
    let p: Vec<_> = s.split('-').collect();
    p.len() == 2
        && p[0].len() == 4
        && p[0]
            .parse::<u16>()
            .is_ok_and(|y| (1900..=2100).contains(&y))
        && p[1].len() == 2
        && p[1].parse::<u8>().is_ok_and(|m| (1..=12).contains(&m))
}
fn text(v: &Option<String>) -> &str {
    v.as_deref().unwrap_or("")
}
fn shown(v: &Option<Value>) -> String {
    match v {
        Some(Value::String(s)) => s.clone(),
        Some(Value::Number(n)) => n.to_string(),
        Some(Value::Bool(b)) => {
            if *b {
                "Y".into()
            } else {
                "N".into()
            }
        }
        _ => String::new(),
    }
}
fn masked(t: &str) -> String {
    let digits: String = t.chars().filter(|c| c.is_ascii_digit()).collect();
    if digits.len() > 4 {
        format!("****-****-****-{}", &digits[digits.len() - 4..])
    } else {
        t.to_owned()
    }
}
fn monetary(r: &Row) -> [Option<i64>; 7] {
    [
        r.original_amount,
        r.billed_principal,
        r.fee,
        r.billed_amount,
        r.remaining,
        r.benefit_amount,
        r.points,
    ]
}
fn recompute(p: &Parsed, c: &Check) -> Option<i64> {
    let metric = c.metric.as_deref()?;
    let mut sum = 0i64;
    let mut count = 0usize;
    let is_adj = metric.starts_with("adjustment_");
    let bank = if is_adj { &p.adjustments } else { &p.rows };
    let key = metric.strip_prefix("adjustment_").unwrap_or(metric);
    if !review::check_month_scope_ok(c, bank) {
        return None;
    }
    for r in bank.iter().filter(|r| review::matches_check(c, r)) {
        count += 1;
        sum = sum.checked_add(review::strict_metric(p, r, key, is_adj)?)?;
    }
    if count == 0 {
        return None;
    }
    Some(sum)
}
// A valid monetary control covers only its own metric and scope.
// A physically identified row can still be outside all printed controls.
fn monetary_scope_issues(p: &Parsed) -> Vec<(bool, usize, &'static str)> {
    let valid: Vec<_> = p
        .checks
        .iter()
        .filter(|c| {
            c.ok && c.expected.is_some()
                && c.expected == c.actual
                && !c.name.trim().is_empty()
                && c.metric.is_some()
                && recompute(p, c) == c.actual
        })
        .collect();
    let mut issues = Vec::new();
    let has = |r: &Row, allowed: &[&str]| {
        valid.iter().any(|c| {
            c.metric.as_deref().is_some_and(|m| allowed.contains(&m)) && review::matches_check(c, r)
        })
    };
    for (i, r) in p.rows.iter().enumerate() {
        let bill = r.billed_principal.is_some()
            || r.billed_amount.is_some()
            || independently_nonbilling(p, i);
        let covered = if bill {
            has(r, &["billed_principal", "billed_amount"])
        } else {
            r.original_amount.is_some() && has(r, &["original_amount"])
        };
        if !covered {
            issues.push((false, i, "scope"));
        }
        // A fee-only control is not a primary-amount control. Nonzero fees
        // also need printed fee or combined billed amount in this row's scope.
        if r.fee.is_some_and(|v| v != 0) && !has(r, &["fee", "billed_amount"]) {
            issues.push((false, i, "fee_scope"));
        }
    }
    for (i, r) in p.adjustments.iter().enumerate() {
        let allowed = if r.process_amount.is_some() {
            "adjustment_process_amount"
        } else if r.billed_amount.is_some() {
            "adjustment_billed_amount"
        } else {
            "adjustment_original_amount"
        };
        if !has(r, &[allowed]) {
            issues.push((true, i, "scope"));
        }
    }
    issues
}
fn exact_iso_date(s: &str) -> bool {
    date_parts(s).is_some_and(|(y, m, d)| s == format!("{y:04}-{m:02}-{d:02}"))
}
fn policy_end_source(r: &Row) -> bool {
    r.period_end_source.as_deref() == Some("printed_installment_window")
}
fn exact_card(a: &Row, b: &Row) -> bool {
    if let Some(card) = a.card.as_deref().filter(|s| !s.trim().is_empty()) {
        b.card.as_deref() == Some(card)
    } else {
        a.statement_card_verified == Some(true) && b.statement_card_verified == Some(true)
    }
}
fn policy_kind(r: &Row) -> bool {
    matches!(
        r.kind.as_deref(),
        Some("연회비" | "수수료" | "부수비용" | "명세서조정" | "혜택차감")
    )
}
fn independently_policy_date(p: &Parsed, r: &Row) -> Option<(&'static str, String)> {
    if r.date_blank_eligible != Some(true)
        || r.date_blank_verified != Some(true)
        || !matches!(
            r.date_blank_evidence.as_deref(),
            Some("native_raw_render_blank" | "explicit_ancillary_section_visible_blank")
        )
        || !policy_kind(r)
        || r.original_date
            .as_deref()
            .is_some_and(|s| !s.trim().is_empty())
    {
        return None;
    }
    let scope = r
        .statement_scope
        .as_deref()
        .filter(|s| !s.trim().is_empty())?;
    let month = match r.statement_month.as_deref() {
        Some(m) if is_month(m) => Some(m),
        v if absent_optional_month(v) => None,
        _ => return None,
    };
    let scope_rows: Vec<_> = p.rows.iter()
        .filter(|x| x.statement_scope.as_deref() == Some(scope)).collect();
    let members: Vec<_> = match month {
        Some(m) => scope_rows.into_iter()
            .filter(|x| x.statement_month.as_deref() == Some(m)).collect(),
        None => {
            if scope_rows.iter().any(|x| !absent_optional_month(x.statement_month.as_deref())) {
                return None;
            }
            scope_rows
        }
    };
    if members.iter().any(|x| invalid_optional_month_evidence(x)
        || x.field_issues.get("statement_month").is_some_and(|v| !v.is_empty())) {
        return None;
    }
    let periods: BTreeSet<_> = members
        .iter()
        .filter_map(|x| x.period_end.as_deref().filter(|s| !s.trim().is_empty()))
        .collect();
    if let Some(end) = r.period_end.as_deref().filter(|s| !s.trim().is_empty()) {
        if !policy_end_source(r)
            || !exact_iso_date(end)
            || periods.len() != 1
            || members.iter().any(|x| {
                x.period_end
                    .as_deref()
                    .is_some_and(|s| !s.trim().is_empty())
                    && !policy_end_source(x)
            })
        {
            return None;
        }
        return Some(("policy_period_end", end.to_owned()));
    }
    if !periods.is_empty() {
        return None;
    }
    if r.card.as_deref().is_none_or(|s| s.trim().is_empty())
        && r.statement_card_verified == Some(true)
    {
        let cards: BTreeSet<_> = members
            .iter()
            .filter_map(|x| x.card.as_deref().filter(|s| !s.trim().is_empty()))
            .collect();
        if cards.len() > 1 {
            return None;
        }
    }
    let latest = members
        .iter()
        .filter(|x| {
            x.date_source.as_deref() == Some("printed")
                && x.date_role.as_deref() == Some("usage")
                && exact_card(r, x)
                && !x.field_issues.get("date").is_some_and(|v| !v.is_empty())
                && !x
                    .field_issues
                    .get("statement_month")
                    .is_some_and(|v| !v.is_empty())
        })
        .filter_map(|x| x.date.as_deref().filter(|d| exact_iso_date(d)))
        .max()?;
    Some(("policy_latest_printed", latest.to_owned()))
}
fn absent_optional_month(value: Option<&str>) -> bool {
    value.is_none_or(|v| v.trim().is_empty())
}
fn exact_nonbilling_link(a: &Row, b: &Row) -> bool {
    let compatible_month=(a.statement_month.as_deref().is_some_and(is_month)
        && a.statement_month == b.statement_month)
        || (absent_optional_month(a.statement_month.as_deref())
            && absent_optional_month(b.statement_month.as_deref()));
    a.page == b.page
        && compatible_month
        && !invalid_optional_month_evidence(a) && !invalid_optional_month_evidence(b)
        && !a.field_issues.get("statement_month").is_some_and(|v| !v.is_empty())
        && !b.field_issues.get("statement_month").is_some_and(|v| !v.is_empty())
        && a.statement_scope
            .as_deref()
            .is_some_and(|v| !v.trim().is_empty())
        && a.statement_scope == b.statement_scope
        && a.card.as_deref().is_some_and(|v| !v.trim().is_empty())
        && a.card == b.card
        && a.merchant.as_deref().is_some_and(|v| !v.trim().is_empty())
        && a.merchant == b.merchant
}
fn nonbilling_row_shape(r: &Row) -> bool {
    r.kind.as_deref() == Some("혜택차감")
        && r.ancillary_nonbilling_verified == Some(true)
        && matches!(
            r.date_source.as_deref(),
            Some("policy_period_end" | "policy_latest_printed")
        )
        && r.date_blank_eligible == Some(true)
        && r.date_blank_verified == Some(true)
        && r.benefit_amount.is_some_and(|v| v < 0)
        && r.original_amount.is_none()
        && r.billed_principal.is_none()
        && r.fee.is_none()
        && r.billed_amount.is_none()
        && r.remaining.is_none()
        && r.points.is_none()
}
fn independently_nonbilling(p: &Parsed, index: usize) -> bool {
    if p.issuer != "SAMSUNG" {
        return false;
    }
    let r = &p.rows[index];
    if !nonbilling_row_shape(r) {
        return false;
    }
    let Some(parent_source) = r.linked_source.as_deref().filter(|s| !s.trim().is_empty()) else {
        return false;
    };
    let candidates: Vec<_> = p
        .rows
        .iter()
        .enumerate()
        .filter(|(_, x)| x.source.as_deref() == Some(parent_source) && x.page == r.page)
        .collect();
    if candidates.len() != 1 {
        return false;
    }
    let (parent_index, parent) = candidates[0];
    if parent_index >= index
        || parent.kind.as_deref() != Some("일시불")
        || !exact_nonbilling_link(r, parent)
    {
        return false;
    }
    let (Some(original), Some(principal)) = (parent.original_amount, parent.billed_principal)
    else {
        return false;
    };
    if original <= 0 || principal < 0 {
        return false;
    }
    // Linked printed benefits must be consecutive after their ordinary row.
    if p.rows[parent_index + 1..index].iter().any(|x| {
        !nonbilling_row_shape(x)
            || x.linked_source.as_deref() != Some(parent_source)
            || !exact_nonbilling_link(x, parent)
    }) {
        return false;
    }
    let mut value = match original.checked_add(parent.benefit_amount.unwrap_or(0)) {
        Some(v) => v,
        None => return false,
    };
    let mut end = parent_index + 1;
    while end < p.rows.len()
        && p.rows[end].linked_source.as_deref() == Some(parent_source)
        && p.rows[end].page == parent.page
    {
        let a = &p.rows[end];
        if !nonbilling_row_shape(a) || !exact_nonbilling_link(a, parent) {
            return false;
        }
        value = match value.checked_add(a.benefit_amount.unwrap()) {
            Some(v) => v,
            None => return false,
        };
        end += 1;
    }
    if p.rows[end..]
        .iter()
        .any(|x| x.linked_source.as_deref() == Some(parent_source) && x.page == parent.page)
    {
        return false;
    }
    index < end && value == principal
}
// The core derives obligatory detail pages from covered_pages; omitted
// parser requirements cannot turn a review into a normal workbook.
// Excluded covers/notices are separate. Inventory covers transactions and
// separate adjustments. This checks the evidence contract, not pixels.
fn physical_evidence(p: &Parsed) -> (BTreeSet<u32>, Vec<String>) {
    let mut errors = Vec::new();
    let mut supplied = BTreeSet::new();
    let mut proved = BTreeSet::new();
    let valid_page = |n: u32| {
        n > 0
            && (n as usize) <= p.source_page_count
            && p.covered_pages.contains(&n)
            && !p.unread_pages.iter().any(|v| v.page == n)
            && !p.excluded_pages.iter().any(|v| v.page == n)
    };
    for pg in &p.physical_pages {
        let mut ids = BTreeSet::new();
        let distinct_page = supplied.insert(pg.page);
        if !valid_page(pg.page)
            || !distinct_page
            || (pg.row_ids.is_empty() && pg.adjustment_row_ids.is_empty())
            || pg
                .row_ids
                .iter()
                .chain(&pg.adjustment_row_ids)
                .any(|x| x.trim().is_empty() || !ids.insert(x))
        {
            proved.remove(&pg.page);
            errors.push(format!("{}쪽 독립 원본 물리행 증거 범위 미확정", pg.page));
            continue;
        }
        let rows: Vec<_> = p.rows.iter().filter(|r| r.page == Some(pg.page)).collect();
        let adjustments: Vec<_> = p
            .adjustments
            .iter()
            .filter(|r| r.page == Some(pg.page))
            .collect();
        let matched = |rs: &[&Row], expected: &[String]| {
            rs.len() == expected.len()
                && rs
                    .iter()
                    .zip(expected)
                    .all(|(r, id)| r.physical_row_id.as_deref() == Some(id.as_str()))
        };
        if !matched(&rows, &pg.row_ids) || !matched(&adjustments, &pg.adjustment_row_ids) {
            errors.push(format!(
                "{}쪽 독립 원본 물리행과 최종 상세행 1:1 불일치",
                pg.page
            ));
        } else {
            proved.insert(pg.page);
        }
    }
    let mut declared = BTreeSet::new();
    for &n in &p.physical_required_pages {
        if !valid_page(n) || !declared.insert(n) || !proved.contains(&n) {
            proved.remove(&n);
            errors.push(format!(
                "{}쪽 필수 독립 원본 물리행 증거 누락/범위 불일치",
                n
            ));
        }
    }
    // Required proof is a core rule independent of parser declaration.
    for &n in &p.covered_pages {
        if !valid_page(n) || !declared.contains(&n) || !proved.contains(&n) {
            proved.remove(&n);
            let msg = format!("{}쪽 필수 독립 원본 물리행 증거 누락/범위 불일치", n);
            if !errors.contains(&msg) {
                errors.push(msg);
            }
        }
    }
    for r in p.rows.iter().chain(&p.adjustments) {
        if r.physical_row_id.is_some() && !r.page.is_some_and(|n| supplied.contains(&n)) {
            errors.push("독립 원본 증거 없는 물리행 ID가 제출되었습니다.".into());
        }
    }
    (proved, errors)
}
fn physical_evidence_errors(p: &Parsed) -> Vec<String> {
    physical_evidence(p).1
}
fn independently_installment_month_day(p: &Parsed, r: &Row) -> Option<String> {
    if !matches!(p.issuer.as_str(),"NH"|"SAMSUNG") || r.kind.as_deref()!=Some("할부")
        || (r.date.is_some() && r.date_source.as_deref()!=Some("printed_installment_period")) || (r.date.is_none() && r.date_source.is_some()) || r.date_blank_eligible==Some(true)
        || r.date_blank_verified==Some(true) || r.date_role.is_some() || r.policy_evidence_date.is_some()
        || r.ancillary_nonbilling_verified==Some(true) || r.linked_source.is_some()
        || r.cancel.as_ref().is_some_and(|v| v!=&Value::Bool(false) && v!=&Value::Null)
        || r.field_issues.values().any(|v| !v.is_empty()) {return None}
    let e=r.installment_date_evidence.as_ref()?;
    if ![e.primary_score,e.reread_score,e.installment_primary_score,e.installment_reread_score].iter().all(|q|(0.85..=1.0).contains(q)){return None}
    if r.page!=Some(e.page) || r.physical_row_id.as_deref()!=Some(e.row_id.as_str())
        || r.source.as_deref()!=Some(e.source.as_str()) || e.row_id.is_empty() || e.source.is_empty()
        || !physical_evidence(p).0.contains(&e.page) {return None}
    let md=|v:&str| -> Option<String> {
        let a=v.trim().replace(['.','/'],"-");let (m,d)=a.split_once('-')?;
        if ![m,d].iter().all(|x| (1..=2).contains(&x.len())&&x.bytes().all(|b|b.is_ascii_digit())) {return None}
        let (m,d)=(m.parse::<u8>().ok()?,d.parse::<u8>().ok()?);
        let c=format!("{m:02}-{d:02}");if !partial_date(&c){return None} Some(c)
    };
    let pair=|v:&str| -> Option<(i64,i64)> {
        let v=v.trim().replace('／',"/");let (a,b)=v.split_once('/')?;
        if ![a,b].iter().all(|x| (1..=2).contains(&x.len())&&x.bytes().all(|b|b.is_ascii_digit())) {return None}
        let (a,b)=(a.parse::<i64>().ok()?,b.parse::<i64>().ok()?);
        (1<=b && b<=a && a<=99).then_some((a,b))
    };
    let day=md(&e.primary)?;
    if md(&e.reread)?!=day || r.original_date.as_deref().is_some_and(|v|md(v).as_deref()!=Some(day.as_str())){return None}
    let (term,round)=pair(&e.installment_primary)?;
    if pair(&e.installment_reread)?!=(term,round) || r.installment_months.as_ref()?.as_i64()!=Some(term)
        || r.installment_round.as_ref()?.as_i64()!=Some(round){return None}
    if !exact_iso_date(&e.start) || !exact_iso_date(&e.end) || e.start>=e.end {return None}
    // Compute day span without treating the unknown transaction year as a candidate.
    let ordinal=|v:&str| -> Option<i64> {
        let (y,m,d)=date_parts(v)?;let y=i64::from(y);let leap=|n:i64| n%4==0&&(n%100!=0||n%400==0);
        let mut n=365*(y-1)+(y-1)/4-(y-1)/100+(y-1)/400;
        for i in 1..m {n+=match i{2=>if leap(y){29}else{28},4|6|9|11=>30,_=>31};}
        Some(n+i64::from(d))
    };
    if !(25..=35).contains(&(ordinal(&e.end)?-ordinal(&e.start)?)){return None}
    if r.usage_period_end_month.as_deref().is_some_and(|x|x!=&e.end[..7]){return None}
    let scope=r.statement_scope.as_deref()?;
    if scope.is_empty() || p.rows.iter().filter(|v|v.statement_scope.as_deref()==Some(scope))
        .any(|v|v.period_start.as_deref().is_some_and(|x|x!=e.start) || v.period_end.as_deref().is_some_and(|x|x!=e.end)
            || v.usage_period_end_month.as_deref().is_some_and(|x|x!=&e.end[..7])) {return None}
    if r.period_start.as_deref()!=Some(e.start.as_str()) || r.period_end.as_deref()!=Some(e.end.as_str())
        || r.period_end_source.as_deref()!=Some("printed_installment_window"){return None}
    if text(&r.merchant).trim().is_empty() || r.original_amount.is_none() || r.billed_principal.is_none() || r.billed_amount.is_none()
        || r.original_amount.is_some_and(|x|x<0) || r.billed_principal.is_some_and(|x|x<0){return None}
    // At least one real, matching printed primary control must recompute. All
    // other controls and fields remain subject to the normal validator.
    if !p.checks.iter().any(|c| c.ok && c.printed_control_verified && c.expected.is_some() && c.expected==c.actual
        && matches!(c.metric.as_deref(),Some("billed_principal"|"billed_amount"))
        && review::matches_check(c,r) && recompute(p,c)==c.expected){return None}
    if round==1 {
        if p.issuer!="NH" || r.date_source.as_deref()!=Some("printed_installment_period") {return None}
        let (sy,_,_)=date_parts(&e.start)?;let (ey,_,_)=date_parts(&e.end)?;
        let mut candidates=Vec::new();
        for y in sy..=ey {let full=format!("{y:04}-{day}");if exact_iso_date(&full) && full>=e.start && full<=e.end {candidates.push(full);}}
        if candidates.len()!=1 || r.date.as_deref()!=Some(candidates[0].as_str()){return None}
    } else if r.date.is_some(){return None}
    Some(day)
}
fn validate(p: &Parsed) -> Summary {
    let mut errors = p.errors.clone();
    errors.extend(physical_evidence_errors(p));
    for (adj, i, k) in monetary_scope_issues(p) {
        errors.push(format!(
            "{} {}행 {} 원문 금액검산 적용 범위 미확인",
            if adj { "별도조정" } else { "거래" },
            i + 1,
            if k == "fee_scope" {
                "수수료/청구액"
            } else {
                "주요 금액"
            }
        ));
    }
    let mut warnings = p.warnings.clone();
    if p.schema != 1 {
        errors.push("파서 출력 형식을 확인하지 못했습니다.".into())
    }
    if issuer_name(&p.issuer).is_none() {
        errors.push("카드사를 확인하지 못했습니다.".into())
    }
    if p.layout.trim().is_empty() {
        errors.push("서식 버전을 확인하지 못했습니다.".into())
    }
    if p.source_page_count == 0 {
        errors.push("PDF 페이지 수를 확인하지 못했습니다.".into())
    }
    let mut pages = BTreeSet::new();
    for &x in &p.covered_pages {
        if x == 0 || x as usize > p.source_page_count || !pages.insert(x) {
            errors.push("상세 페이지 범위가 중복되거나 잘못됐습니다.".into());
        }
    }
    for x in &p.excluded_pages {
        if x.page == 0
            || x.page as usize > p.source_page_count
            || x.reason.trim().is_empty()
            || !pages.insert(x.page)
        {
            errors.push("제외한 페이지의 범위 또는 사유를 확인하지 못했습니다.".into())
        }
    }
    for x in &p.unread_pages {
        if x.page == 0
            || x.page as usize > p.source_page_count
            || x.reason.trim().is_empty()
            || !pages.insert(x.page)
        {
            errors.push("미판독 페이지의 원래 쪽번호 또는 사유를 확인하지 못했습니다.".into());
        }
        errors.push(format!("원본 {}쪽 미확정: {}", x.page, x.reason));
    }
    if pages.len() != p.source_page_count {
        errors
            .push("읽거나 제외 또는 미판독한 페이지의 전체 범위가 PDF와 일치하지 않습니다.".into())
    }
    if p.rows.is_empty() {
        errors.push("이용내역을 찾지 못했습니다.".into())
    }
    let valid_checks = p
        .checks
        .iter()
        .filter(|c| {
            c.ok && c.expected.is_some()
                && c.expected == c.actual
                && !c.name.trim().is_empty()
                && c.metric
                    .as_ref()
                    .is_none_or(|_| recompute(p, c) == c.actual)
        })
        .count();
    if p.checks.is_empty() {
        errors.push("원본에 표시된 건수 또는 금액과 대조하지 못했습니다.".into());
    }
    for c in &p.checks {
        if c.expected.is_none()
            || c.actual.is_none()
            || !c.ok
            || c.expected != c.actual
            || c.name.trim().is_empty()
        {
            errors.push(format!("원본 대조 실패: {}", c.name));
        }
        if c.metric.is_some() && recompute(p, c) != c.actual {
            errors.push(format!("최종 행으로 재산출할 때 대조 실패: {}", c.name));
        }
    }
    let recomputed_checks = p
        .checks
        .iter()
        .filter(|c| c.metric.is_some() && c.actual.is_some() && recompute(p, c) == c.actual)
        .count();
    if !p.checks.iter().any(|c| {
        matches!(
            c.metric.as_deref(),
            Some("original_amount" | "billed_principal" | "billed_amount")
        ) && c.ok
            && c.expected.is_some()
            && c.expected == c.actual
            && recompute(p, c) == c.actual
    }) {
        errors.push("최종 거래행으로 원본 금액을 다시 대조할 수 없습니다.".into())
    }
    let mut partial_date_count = 0;
    let mut installment_year_unknown_rows=0;
    let mut missing_month_count = 0;
    let mut row_sources = BTreeSet::new();
    let mut user_supplied_period_rows = 0usize;
    let mut policy_date_rows = 0usize;
    let mut scan_year_rows = 0usize;
    let mut used_context = BTreeSet::new();
    let mut context = std::collections::BTreeMap::new();
    for c in &p.verified_segments {
        if p.issuer != "HYUNDAI"
            || !c.attestation
            || c.start_page == 0
            || c.start_page as usize > p.source_page_count
            || !is_month(&c.statement_month)
            || c.transaction_year.is_some_and(|y| !(1900..=2100).contains(&y))
            || context.insert(c.start_page, c).is_some()
        {
            errors.push("현대 구간별 사용자 제공 연월 근거가 유효하지 않습니다.".into());
        }
    }
    let mut totals = [0i64; 4];
    let mut present = [false; 4];
    let mut row_pages = BTreeSet::new();
    for (i, r) in p.rows.iter().enumerate() {
        let n = i + 1;
        if r.printed_month_day.is_some() {
            errors.push(format!("{n}행 원문 월일은 연도 미확정 검토값입니다."));
        }
        let policy_date = matches!(
            r.date_source.as_deref(),
            Some("policy_period_end" | "policy_latest_printed")
        );
        if policy_date {
            let expected = independently_policy_date(p, r);
            if !expected.as_ref().is_some_and(|(src, d)| {
                r.date_source.as_deref() == Some(*src)
                    && r.date.as_deref() == Some(d.as_str())
                    && r.policy_evidence_date.as_deref() == Some(d.as_str())
                    && r.date_role.as_deref() == Some("ancillary_policy")
                    && !r.field_issues.get("date").is_some_and(|v| !v.is_empty())
            }) {
                errors.push(format!("{n}행 원문 무일자 부수항목 날짜 대체 근거 불일치"));
            } else {
                policy_date_rows += 1;
            }
        } else if r.date_blank_eligible == Some(true) {
            errors.push(format!("{n}행 원문 무일자 부수항목 날짜 업무규칙 미확정"));
        }
        if r.date_source.as_deref() == Some("scan") {
            scan_year_rows += 1;
            if !scan_date_holds(p, r) {
                errors.push(format!("{n}행 스캔 날짜로 정한 이용일 연도의 근거가 맞지 않습니다."));
            }
        }
        let user_date = r.date_source.as_deref() == Some("user");
        let user_period = r.period_source.as_deref() == Some("user");
        if user_date || user_period {
            user_supplied_period_rows += 1;
            if let Some(c) = r.segment_start_page.and_then(|k| context.get(&k)) {
                used_context.insert(c.start_page);
                if user_date
                    && match c.transaction_year {
                        Some(y) => r.date.as_deref().and_then(date_parts).map(|v| v.0) != Some(y),
                        None => !hyundai_user_date_is_most_recent(r, c),
                    }
                {
                    errors.push(format!("{n}행 이용일 연도가 사용자 입력 근거와 다릅니다."));
                }
                if user_period && r.statement_month.as_deref() != Some(c.statement_month.as_str()) {
                    errors.push(format!("{n}행 청구월이 사용자 입력 근거와 다릅니다."));
                }
            } else {
                errors.push(format!("{n}행 사용자 제공 연월의 구간 근거가 없습니다."));
            }
        }
        if r.field_issues.values().any(|v| !v.is_empty()) {
            errors.push(format!("{n}행 원본 미확정 필드가 있습니다."));
        }
        if !r.page.is_some_and(|x| p.covered_pages.contains(&x)) {
            errors.push(format!("{n}행의 원본 페이지를 확인하지 못했습니다."));
        } else {
            row_pages.insert(r.page.unwrap());
        }
        if let Some(src) = r.source.as_deref().filter(|s| !s.trim().is_empty()) {
            if !row_sources.insert((r.page, src)) {
                errors.push(format!("{n}행의 동일 원본 행 위치가 반복됩니다."));
            }
        }
        if text(&r.merchant).trim().is_empty() {
            errors.push(format!("{n}행 가맹점 또는 조정 설명 누락"));
        }
        let permitted_installment=independently_installment_month_day(p,r).is_some();
        if r.installment_date_evidence.is_some() && !permitted_installment {
            errors.push(format!("{n}행 원문 월일/할부연도 증거 불일치"));
        }
        match r.date.as_deref() {
            None if permitted_installment => installment_year_unknown_rows+=1,
            Some(d) if date_parts(d).is_some() => {}
            Some(d) if partial_date(d) => partial_date_count += 1,
            _ => errors.push(format!("{n}행 이용일을 확인하지 못했습니다.")),
        }
        if r.statement_month.as_deref().is_none_or(|v| v.trim().is_empty()) {
            missing_month_count += 1;
        }
        if invalid_optional_month_evidence(r) {
            errors.push(format!("{n}행 청구월 또는 검산 월 근거 형식/상충 확인 필요"));
        }
        let no_primary_money = monetary(r).into_iter().take(4).all(|v| v.is_none());
        let nonbilling_valid =
            r.ancillary_nonbilling_verified == Some(true) && independently_nonbilling(p, i);
        if r.ancillary_nonbilling_verified == Some(true) && !nonbilling_valid {
            errors.push(format!("{n}행 연결된 별도 혜택 차감 근거/원금 대조 실패"));
        }
        if no_primary_money && !nonbilling_valid {
            errors.push(format!("{n}행 금액 없음"));
        }
        if let (Some(pr), Some(fee), Some(bill)) = (r.billed_principal, r.fee, r.billed_amount) {
            if pr.checked_add(fee) != Some(bill) {
                errors.push(format!("{n}행 당월 원금+수수료와 결제금액 불일치"));
            }
        }
        if monetary(r)
            .into_iter()
            .flatten()
            .any(|a| !(-MAX_SAFE_AMOUNT..=MAX_SAFE_AMOUNT).contains(&a))
        {
            errors.push(format!("{n}행 금액이 Excel 정확 범위를 벗어납니다."))
        }
        for (col, v) in [
            r.original_amount,
            r.billed_principal,
            r.fee,
            r.billed_amount,
        ]
        .into_iter()
        .enumerate()
        {
            if let Some(z) = v {
                present[col] = true;
                match totals[col].checked_add(z) {
                    Some(a) => totals[col] = a,
                    None => errors.push("금액 합계 오버플로".into()),
                }
            }
        }
    }
    for (i, r) in p.adjustments.iter().enumerate() {
        if invalid_optional_month_evidence(r) {
            errors.push(format!("부가내역 {}행 청구월 또는 검산 월 근거 형식/상충 확인 필요", i + 1));
        }
        if r.field_issues.values().any(|v| !v.is_empty()) {
            errors.push(format!("부가내역 {}행 원본 미확정 필드가 있습니다.", i + 1));
        }
        if !r.page.is_some_and(|x| p.covered_pages.contains(&x))
            || text(&r.merchant).trim().is_empty()
        {
            errors.push(format!("부가내역 {}행 위치 또는 설명 누락", i + 1));
        }
        if r.process_amount
            .or(r.original_amount)
            .or(r.billed_amount)
            .is_none()
        {
            errors.push(format!("부가내역 {}행 금액 누락", i + 1));
        }
        if !r.date.as_deref().is_some_and(|v| date_parts(v).is_some())
            || !r
                .process_date
                .as_deref()
                .is_some_and(|v| date_parts(v).is_some())
        {
            errors.push(format!("부가내역 {}행 이용일 또는 처리일 미확인", i + 1));
        }
    }
    if context.keys().any(|k| !used_context.contains(k)) {
        errors.push("적용하지 않은 사용자 제공 연월 구간이 있습니다.".into());
    }
    if user_supplied_period_rows > 0 {
        warnings.push(format!("총 {user_supplied_period_rows}개 행에 사용자가 문서 외 증빙으로 제공한 연월을 적용했습니다. 적요의 근거를 확인하세요."));
    }
    // A declared detail page must contribute a transaction. Summary-only pages must be specifically explained.
    for &pg in &p.covered_pages {
        if !row_pages.contains(&pg) {
            errors.push(format!("{pg}쪽 상세표 행을 확인하지 못했습니다."))
        }
    }
    if partial_date_count > 0 {
        errors.push(format!("{partial_date_count}행 이용일의 연도를 원문에서 확인하지 못했습니다. 검토필요 출력의 해당 날짜는 미확정으로 표시합니다."))
    }
    if missing_month_count > 0 {
        warnings.push(format!("{missing_month_count}행 청구월이 원문에 없어 공란으로 유지합니다."))
    }
    if scan_year_rows > 0 {
        warnings.push(format!("명세서에 연도가 없어 {scan_year_rows}개 행의 이용일 연도를 스캔 날짜({})로 정했습니다. 1년 넘게 지나 스캔한 명세서라면 연도를 고쳐야 합니다.", text(&p.scan_date)));
    }
    if policy_date_rows > 0 {
        warnings.push(format!("총 {policy_date_rows}개 행은 원문 무일자 부수항목에 대한 사용자 업무규칙으로 이용일을 보완했습니다. 원문 인쇄일이 아닌 근거는 적요에 표시합니다."));
    }
    errors.extend(review::strict_required_issues(p));
    errors.sort();
    errors.dedup();
    warnings.sort();
    warnings.dedup();
    Summary {
        status: if errors.is_empty() {
            if installment_year_unknown_rows > 0 {
                let mut tags=Vec::new();
                if user_supplied_period_rows>0 {tags.push("사용자 연월 입력");}
                if policy_date_rows>0 {tags.push("무일자 업무규칙");}
                tags.push("할부연도 미확인");
                format!("검산통과({})",tags.join("·"))
            } else if user_supplied_period_rows > 0 && policy_date_rows > 0 {
                "검산통과(사용자 연월·무일자 규칙)".into()
            } else if user_supplied_period_rows > 0 {
                "검산통과(사용자 연월 입력)".into()
            } else if policy_date_rows > 0 {
                "검산통과(무일자 업무규칙)".into()
            } else {
                "검산통과".into()
            }
        } else {
            "미검증".into()
        },
        issuer: issuer_name(&p.issuer).unwrap_or("미확인").into(),
        layout: p.layout.clone(),
        source_pages: p.source_page_count,
        rows: p.rows.len(),
        checks: p.checks.len(),
        passed_checks: valid_checks,
        warnings,
        errors,
        output: None,
        original_amount_total: present[0].then_some(totals[0]),
        billed_principal_total: present[1].then_some(totals[1]),
        fee_total: present[2].then_some(totals[2]),
        billed_amount_total: present[3].then_some(totals[3]),
        adjustments: p.adjustments.len(),
        recomputed_checks,
        user_supplied_period_rows,
        policy_date_rows,
        installment_year_unknown_rows,
        review_saved: false,
        review_source_items: Vec::new(),
        review_unknown_cells: 0,
        review_affected_rows: 0,
        review_candidate_count: 0,
        review_totals_partial: false,
        unread_pages: p.unread_pages.len(),
    }
}
// Do not repurpose the existing internal statement_month scope in Excel J.
// Typed alternatives retain different meanings even when their values coincide.
fn scope_month_evidence_ok(r: &Row) -> bool {
    let scope = r.statement_month.as_deref();
    if !scope.is_some_and(is_month) {
        return false;
    }
    for value in [
        &r.printed_statement_month,
        &r.payment_month,
        &r.usage_period_end_month,
    ] {
        if value.as_deref().is_some_and(|v| !is_month(v)) {
            return false;
        }
    }
    match r.statement_month_basis.as_deref() {
        Some("printed_statement") => r.printed_statement_month.as_deref() == scope,
        Some("payment_date") => r.payment_month.as_deref() == scope,
        Some("usage_period_end") => r.usage_period_end_month.as_deref() == scope,
        Some("user_attested") => r.period_source.as_deref() == Some("user"),
        _ => false,
    }
}
// Missing month metadata is legal; a supplied malformed typed label or an
// unsubstantiated basis is not. An untyped legacy scope string alone may be
// retained as metadata, but cannot act as a monetary check selector.
fn invalid_optional_month_evidence(r: &Row) -> bool {
    r.statement_month.as_deref().is_some_and(|v| !v.trim().is_empty() && !is_month(v))
        || [&r.printed_statement_month, &r.payment_month, &r.usage_period_end_month]
            .iter().any(|v| v.as_deref().is_some_and(|s| !is_month(s)))
        || ((r.statement_month_basis.is_some() || r.printed_statement_month.is_some())
            && !scope_month_evidence_ok(r))
}
fn explicit_billing_month(r: &Row) -> Option<&str> {
    if !scope_month_evidence_ok(r)
        || r.field_issues
            .get("statement_month")
            .is_some_and(|v| !v.is_empty())
    {
        return None;
    }
    r.printed_statement_month.as_deref().filter(|v| is_month(v))
}
fn append_month_provenance(note: &mut String, r: &Row) {
    let mut append = |label: &str, value: &Option<String>| {
        if let Some(month) = value.as_deref().filter(|v| is_month(v)) {
            let m = format!("{label}: {month}");
            if !note.contains(&m) {
                if !note.is_empty() {
                    note.push_str(" / ");
                }
                note.push_str(&m);
            }
        }
    };
    // These are independently labeled source fields, not substitutions for J.
    append("원문 결제월", &r.payment_month);
    append("원문 이용기간 종료월", &r.usage_period_end_month);
    if r.period_source.as_deref() == Some("user") {
        append(
            "검산기준월 사용자 입력값 (원문 청구월 아님)",
            &r.statement_month,
        );
    }
    if scope_month_evidence_ok(r) && r.statement_month_basis.as_deref() != Some("user_attested") {
        let basis = match r.statement_month_basis.as_deref() {
            Some("printed_statement") => "명시 명세월",
            Some("payment_date") => "결제일",
            Some("usage_period_end") => "이용기간 종료일",
            Some("user_attested") => "사용자 확인",
            _ => "",
        };
        let label = format!("검산 범위 기준월({basis})");
        append(&label, &r.statement_month);
    }
}
fn write_xlsx(p: &Parsed, path: &Path) -> AnyResult<()> {
    if path.exists() {
        return Err("출력 파일이 이미 있습니다. 다른 이름을 선택하세요.".into());
    }
    let mut w = Workbook::new();
    let sheet = w.add_worksheet();
    sheet.set_name("거래내역")?;
    let head = Format::new()
        .set_bold()
        .set_font_color("#FFFFFF")
        .set_background_color("#214B71");
    let won = Format::new().set_num_format("#,##0;[Red]-#,##0;0");
    let date_fmt = Format::new().set_num_format("yyyy-mm-dd");
    for (i, h) in HEADERS.iter().enumerate() {
        sheet.write_string_with_format(0, i as u16, *h, &head)?;
        sheet.set_column_width(
            i as u16,
            match i {
                3 => 38,
                8 => 30,
                1 | 4 => 22,
                2 | 9 => 15,
                _ => 16,
            },
        )?;
    }
    sheet.set_freeze_panes(1, 0)?;
    for (i, r) in p.rows.iter().enumerate() {
        let at = (i + 1) as u32;
        sheet.write_string(at, 0, issuer_name(&p.issuer).unwrap_or("미확인"))?;
        let mut write = |c: u16, s: &str| -> Result<(), rust_xlsxwriter::XlsxError> {
            if !s.is_empty() {
                sheet.write_string(at, c, s)?;
            }
            Ok(())
        };
        write(1, &masked(text(&r.card)))?;
        write(3, text(&r.merchant))?;
        write(4, text(&r.approval_no))?;
        let cancel = if r.cancel.is_some() {
            shown(&r.cancel)
        } else if text(&r.kind).contains("취소") || text(&r.kind).eq_ignore_ascii_case("cancel") {
            "Y".into()
        } else {
            String::new()
        };
        write(6, &cancel)?;
        write(
            7,
            &if r.installment_months.is_some() {
                shown(&r.installment_months)
            } else {
                shown(&r.installment)
            },
        )?;
        let mut note = text(&r.note).replace(
            "청구월: 사용자 제공",
            "검산기준월: 사용자 제공 (원문 청구월 아님)",
        );
        for (user, mark) in [
            (
                r.date_source.as_deref() == Some("user"),
                "이용일 연도: 사용자 제공",
            ),
            (r.date_source.as_deref() == Some("scan"), "연도: 스캔 날짜 기준"),
            (
                r.period_source.as_deref() == Some("user"),
                "검산기준월: 사용자 제공 (원문 청구월 아님)",
            ),
        ] {
            if user && !note.contains(mark) {
                if !note.is_empty() {
                    note.push_str(" / ");
                }
                note.push_str(mark);
            }
        }
        let policy_note = match r.date_source.as_deref() {
            Some("policy_period_end") => "이용일: 업무규칙(인쇄 일시불·할부 기간 말일)",
            Some("policy_latest_printed") => {
                "이용일: 업무규칙(동일 명세서·카드 원문 이용일 최댓값)"
            }
            _ => "",
        };
        if !policy_note.is_empty() && !note.contains(policy_note) {
            if !note.is_empty() {
                note.push_str(" / ");
            }
            note.push_str(policy_note);
        }
        if let Some(day)=independently_installment_month_day(p,r).filter(|_|r.date.is_none()) {
            if !note.is_empty(){note.push_str(" / ");}
            note.push_str(&format!("원문 이용일 {day}, 연도 미확인"));
        }
        append_month_provenance(&mut note, r);
        write(8, &note)?;
        write(9, explicit_billing_month(r).unwrap_or(""))?;
        write(10, &shown(&r.installment_round))?;
        write(15, text(&r.benefit_type))?;
        write(17, text(&r.foreign_currency))?;
        write(18, &shown(&r.foreign_amount))?;
        write(20, text(&r.kind))?;
        if let Some(s) = r.date.as_deref() {
            if let Some((y, m, d)) = date_parts(s) {
                sheet.write_datetime_with_format(
                    at,
                    2,
                    ExcelDateTime::from_ymd(y, m, d)?,
                    &date_fmt,
                )?;
            } else if !s.is_empty() {
                sheet.write_string(at, 2, s)?;
            }
        }
        for (col, val) in [
            (5, r.original_amount),
            (11, r.billed_principal),
            (12, r.fee),
            (13, r.billed_amount),
            (14, r.remaining),
            (16, r.benefit_amount),
            (19, r.points),
        ] {
            if let Some(z) = val {
                if (-MAX_SAFE_AMOUNT..=MAX_SAFE_AMOUNT).contains(&z) {
                    sheet.write_number_with_format(at, col, z as f64, &won)?
                } else {
                    return Err("엑셀 숫자 정확 범위 초과".into());
                };
            }
        }
    }
    if !p.rows.is_empty() {
        sheet.autofilter(0, 0, p.rows.len() as u32, HEADERS.len() as u16 - 1)?;
    }
    if !p.adjustments.is_empty() {
        let a = w.add_worksheet();
        a.set_name("참고_별도조정")?;
        let headers = [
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
        for (i, h) in headers.iter().enumerate() {
            a.write_string_with_format(0, i as u16, *h, &head)?;
            a.set_column_width(i as u16, if i == 2 { 38 } else { 20 })?;
        }
        for (i, r) in p.adjustments.iter().enumerate() {
            let at = (i + 1) as u32;
            if let Some(z) = r.page {
                a.write_number(at, 0, z as f64)?;
            }
            for (c, v) in [
                (1, &r.date),
                (2, &r.merchant),
                (4, &r.process_date),
                (6, &r.process_result),
                (7, &r.location),
                (8, &r.note),
            ] {
                if let Some(z) = v {
                    a.write_string(at, c, z)?;
                }
            }
            for (c, v) in [
                (3, r.original_amount),
                (5, r.process_amount.or(r.billed_amount)),
            ] {
                if let Some(z) = v {
                    if !(-MAX_SAFE_AMOUNT..=MAX_SAFE_AMOUNT).contains(&z) {
                        return Err("조정금액 정확 범위 초과".into());
                    }
                    a.write_number_with_format(at, c, z as f64, &won)?;
                }
            }
        }
        a.set_freeze_panes(1, 0)?;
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
fn run() -> AnyResult<u8> {
    let args: Vec<String> = env::args().skip(1).collect();
    if args.len() < 2
        || args.len() > 3
        || args
            .get(2)
            .is_some_and(|x| x != "--draft" && x != "--review")
    {
        return Err("사용법: cardocr-core parsed.json output.xlsx [--draft|--review]".into());
    }
    let parsed: Parsed = serde_json::from_slice(&fs::read(&args[0])?)?;
    let mut s = validate(&parsed);
    // Legacy --draft is now an explicit alias of safe review; no raw uncertain export.
    let review_mode = !s.errors.is_empty()
        && args
            .get(2)
            .is_some_and(|x| x == "--review" || x == "--draft");
    if parsed.rows.len() > 1_048_575 || parsed.adjustments.len() > 1_048_575 {
        return Err("Excel 행 한도 초과".into());
    }
    if review_mode {
        let path = review::review_path(Path::new(&args[1]));
        let info = review::build_review(&parsed, &s);
        review::write_review(&parsed, &path, &s, &info)?;
        s.status = "검토필요 저장".into();
        s.output = Some(path.to_string_lossy().into_owned());
        s.review_saved = true;
        s.review_source_items = review::source_items(&parsed, &info);
        s.review_unknown_cells = info.cell_count;
        s.review_affected_rows = info.row_count;
        s.review_candidate_count = info.candidates.len();
        s.review_totals_partial = true;
        s.original_amount_total = review::confirmed_total(&parsed, "original_amount", &info);
        s.billed_principal_total = review::confirmed_total(&parsed, "billed_principal", &info);
        s.fee_total = review::confirmed_total(&parsed, "fee", &info);
        s.billed_amount_total = review::confirmed_total(&parsed, "billed_amount", &info);
    } else if !parsed.rows.is_empty() && s.errors.is_empty() {
        let path = PathBuf::from(&args[1]);
        write_xlsx(&parsed, &path)?;
        s.output = Some(path.to_string_lossy().into_owned());
    }
    println!("{}", serde_json::to_string(&s)?);
    Ok(if s.errors.is_empty() { 0 } else { 2 })
}
fn main() -> ExitCode {
    match run() {
        Ok(n) => ExitCode::from(n),
        Err(e) => {
            eprintln!("변환 중단: {e}");
            ExitCode::from(1)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn sample() -> Parsed {
        serde_json::from_value(serde_json::json!({"schema":1,"issuer":"NH","layout":"가상","source_page_count":1,"covered_pages":[1],"physical_required_pages":[1],"physical_pages":[{"page":1,"row_ids":["p1:r1"]}],"rows":[{"page":1,"physical_row_id":"p1:r1","statement_month":"2026-01","statement_month_basis":"printed_statement","printed_statement_month":"2026-01","date":"2025-12-31","merchant":"가상상점","original_amount":12000,"billed_principal":4000,"fee":10,"billed_amount":4010,"type":"할부","card":"0000000000000001","approval_no":"000012"}],"checks":[{"name":"당월 원금","expected":4000,"actual":4000,"ok":true,"metric":"billed_principal","statement_month":"2026-01"},{"name":"당월 수수료","expected":10,"actual":10,"ok":true,"metric":"fee","statement_month":"2026-01"}]})).unwrap()
    }
    #[test]
    fn audit7_missing_parser_marker_and_inventory_never_normal() {
        for issuer in ["NH", "SHINHAN", "SAMSUNG", "HYUNDAI", "KB"] {
            let mut p = sample();
            p.issuer = issuer.into();
            assert!(
                validate(&p).errors.is_empty(),
                "{issuer}: {:?}",
                validate(&p).errors
            );
            p.physical_required_pages.clear();
            assert!(
                !validate(&p).errors.is_empty(),
                "{issuer} missing declaration"
            );
            p.physical_pages.clear();
            p.rows[0].physical_row_id = None;
            assert!(
                !validate(&p).errors.is_empty(),
                "{issuer} missing all proof"
            );
        }
    }
    #[test]
    fn audit7_covered_detail_page_and_separate_adjustment_require_proof() {
        let mut p = sample();
        p.source_page_count = 2;
        p.covered_pages.push(2);
        assert!(!physical_evidence_errors(&p).is_empty());
        p.covered_pages.pop();
        p.excluded_pages.push(Exclusion {
            page: 2,
            reason: "synthetic cover".into(),
        });
        assert!(validate(&p).errors.is_empty());
        let mut a = sample().rows.pop().unwrap();
        a.physical_row_id = Some("p1:a1".into());
        a.process_amount = Some(-100);
        a.process_date = Some("2026-01-01".into());
        p.adjustments.push(a);
        p.checks.push(Check {
            name: "synthetic adjustment".into(),
            expected: Some(-100),
            actual: Some(-100),
            ok: true,
            metric: Some("adjustment_process_amount".into()),
            page: Some(1),
            ..Default::default()
        });
        assert!(!validate(&p).errors.is_empty());
        p.physical_pages[0].adjustment_row_ids = vec!["p1:a1".into()];
        assert!(validate(&p).errors.is_empty(), "{:?}", validate(&p).errors);
    }
    #[test]
    fn audit6_printed_billing_month_not_inferred_from_scope() {
        let mut p = sample();
        let r = &mut p.rows[0];
        r.statement_month_basis = Some("usage_period_end".into());
        r.usage_period_end_month = Some("2026-01".into());
        r.payment_month = Some("2026-02".into());
        r.printed_statement_month = Some("2026-03".into());
        assert_eq!(explicit_billing_month(r), Some("2026-03"));
        assert!(validate(&p).errors.is_empty(), "{:?}", validate(&p).errors);
        p.rows[0].printed_statement_month = None;
        assert_eq!(explicit_billing_month(&p.rows[0]), None);
        assert!(validate(&p).errors.is_empty(), "{:?}", validate(&p).errors);
        p.rows[0].printed_statement_month = Some("2026-03".into());
        p.rows[0].usage_period_end_month = Some("2026-04".into());
        assert_eq!(explicit_billing_month(&p.rows[0]), None);
        assert!(!validate(&p).errors.is_empty());
    }
    #[test]
    fn valid_sample() {
        let p = sample();
        let s = validate(&p);
        assert!(s.errors.is_empty());
        assert_eq!(s.billed_principal_total, Some(4000));
    }
    #[test]
    fn nonmatching_totals_never_pass() {
        let mut p = sample();
        p.checks[0].expected = Some(4001);
        assert!(!validate(&p).errors.is_empty());
    }
    #[test]
    fn missing_page_never_pass() {
        let mut p = sample();
        p.source_page_count = 2;
        assert!(!validate(&p).errors.is_empty());
    }
    #[test]
    fn no_guessed_dates() {
        let mut p = sample();
        p.rows[0].date = Some("2026-02-31".into());
        assert!(!validate(&p).errors.is_empty());
        p.rows[0].date = Some("02-28".into());
        assert!(!validate(&p).errors.is_empty());
    }
    #[test]
    fn protect_output_and_mask() {
        let d = tempfile::tempdir().unwrap();
        let p = sample();
        let output = d.path().join("test.xlsx");
        write_xlsx(&p, &output).unwrap();
        let before = fs::read(&output).unwrap();
        assert!(write_xlsx(&p, &output).is_err());
        assert_eq!(before, fs::read(&output).unwrap());
        assert_eq!(masked("0000000000000001"), "****-****-****-0001");
    }
    #[test]
    fn stale_check_cannot_pass() {
        let mut p = sample();
        p.checks[0].metric = Some("billed_principal".into());
        p.rows[0].billed_principal = Some(3999);
        assert!(!validate(&p).errors.is_empty());
    }
    #[test]
    fn scope_selects_correct_month() {
        let mut p = sample();
        p.checks[0].metric = Some("billed_principal".into());
        p.checks[0].statement_month = Some("2026-01".into());
        p.checks[0].page = Some(1);
        assert_eq!(validate(&p).recomputed_checks, 2);
        p.checks[0].statement_month = Some("2026-02".into());
        assert!(!validate(&p).errors.is_empty());
    }
    #[test]
    fn no_scope_monetary_guard() {
        let mut p = sample();
        p.checks[0].metric = None;
        assert!(!validate(&p).errors.is_empty());
    }
    #[test]
    fn arithmetic_and_original_row_identity() {
        let mut p = sample();
        p.rows[0].billed_amount = Some(4009);
        assert!(!validate(&p).errors.is_empty());
        p.rows[0].billed_amount = Some(4010);
        p.rows[0].source = Some("synthetic row".into());
        let mut same = sample().rows.pop().unwrap();
        same.source = Some("synthetic row".into());
        p.rows.push(same);
        p.checks[0].expected = Some(8000);
        p.checks[0].actual = Some(8000);
        assert!(!validate(&p).errors.is_empty());
    }
    #[test]
    fn missing_month_and_short_mask() {
        let mut p = sample();
        p.rows[0].statement_month = None;
        assert!(!validate(&p).errors.is_empty());
        assert_eq!(masked("12345678"), "****-****-****-5678");
    }
    #[test]
    fn separate_adjustments_never_merged() {
        let mut p = sample();
        let mut a = sample().rows.pop().unwrap();
        a.process_amount = Some(-100);
        a.process_date = Some("2026-01-01".into());
        a.physical_row_id = Some("p1:a1".into());
        p.physical_pages[0].adjustment_row_ids = vec!["p1:a1".into()];
        p.adjustments.push(a);
        let a = Check {
            name: "가상 조정".into(),
            expected: Some(-100),
            actual: Some(-100),
            ok: true,
            metric: Some("adjustment_process_amount".into()),
            statement_month: None,
            page: Some(1),
            ..Default::default()
        };
        p.checks.push(a);
        let s = validate(&p);
        assert!(s.errors.is_empty());
        assert_eq!(s.billed_principal_total, Some(4000));
        assert_eq!(s.adjustments, 1);
    }
    #[test]
    fn financial_scope_covers_every_row_even_with_physical_inventory() {
        let mut p = sample();
        p.source_page_count = 2;
        p.covered_pages = vec![1, 2];
        let mut extra = sample().rows.pop().unwrap();
        extra.page = Some(2);
        extra.original_amount = Some(999999);
        extra.billed_principal = Some(999999);
        extra.fee = Some(0);
        extra.billed_amount = Some(999999);
        p.rows[0].physical_row_id = Some("p1:r1".into());
        extra.physical_row_id = Some("p2:r1".into());
        p.rows.push(extra);
        p.physical_required_pages = vec![1, 2];
        p.physical_pages = vec![
            PhysicalPage {
                page: 1,
                row_ids: vec!["p1:r1".into()],
                ..Default::default()
            },
            PhysicalPage {
                page: 2,
                row_ids: vec!["p2:r1".into()],
                ..Default::default()
            },
        ];
        for c in &mut p.checks {
            c.page = Some(1);
        }
        assert!(physical_evidence_errors(&p).is_empty());
        let s = validate(&p);
        assert_eq!(s.passed_checks, 2);
        assert!(!s.errors.is_empty());
        p.checks.push(Check {
            name: "p2 fee-only".into(),
            expected: Some(0),
            actual: Some(0),
            ok: true,
            metric: Some("fee".into()),
            page: Some(2),
            ..Default::default()
        });
        assert!(!validate(&p).errors.is_empty());
        p.checks.push(Check {
            name: "p2 amount".into(),
            expected: Some(999999),
            actual: Some(999999),
            ok: true,
            metric: Some("billed_principal".into()),
            page: Some(2),
            ..Default::default()
        });
        assert!(validate(&p).errors.is_empty());
        p.checks.last_mut().unwrap().statement_month = Some("2032-07".into());
        assert!(!validate(&p).errors.is_empty());
    }
    #[test]
    fn fee_and_primary_control_are_not_interchangeable() {
        let mut p = sample();
        p.checks.pop();
        assert!(!validate(&p).errors.is_empty());
        p.checks.push(Check {
            name: "combined billed".into(),
            expected: Some(4010),
            actual: Some(4010),
            ok: true,
            metric: Some("billed_amount".into()),
            page: Some(1),
            ..Default::default()
        });
        assert!(validate(&p).errors.is_empty());
    }
    #[test]
    fn adjustment_check_must_cover_adjustment_not_primary_row() {
        let mut p = sample();
        let mut a = sample().rows.pop().unwrap();
        a.process_amount = Some(-100);
        a.process_date = Some("2026-01-01".into());
        a.physical_row_id = Some("p1:a1".into());
        p.physical_pages[0].adjustment_row_ids = vec!["p1:a1".into()];
        p.adjustments.push(a);
        assert!(!validate(&p).errors.is_empty());
        p.checks.push(Check {
            name: "조정 처리금액".into(),
            expected: Some(-100),
            actual: Some(-100),
            ok: true,
            metric: Some("adjustment_process_amount".into()),
            page: Some(1),
            ..Default::default()
        });
        assert!(validate(&p).errors.is_empty());
    }
    #[test]
    fn source_installments_are_not_deduplicated() {
        let mut p = sample();
        let second=serde_json::from_value::<Row>(serde_json::json!({"page":1,"statement_month":"2026-02","date":"2025-12-31","merchant":"가상상점","original_amount":12000,"billed_principal":4000,"fee":10,"billed_amount":4010,"type":"할부"})).unwrap();
        p.rows.push(second);
        let s = validate(&p);
        assert_eq!(s.rows, 2);
        assert_eq!(s.billed_principal_total, Some(8000));
    }
    #[test]
    fn explicit_user_period_is_separately_verified() {
        let mut p = sample();
        p.issuer = "HYUNDAI".into();
        p.rows[0].date_source = Some("user".into());
        p.rows[0].period_source = Some("user".into());
        p.rows[0].segment_start_page = Some(1);
        assert!(!validate(&p).errors.is_empty());
        p.verified_segments.push(VerifiedSegment {
            start_page: 1,
            statement_month: "2026-01".into(),
            transaction_year: Some(2025),
            attestation: true,
        });
        assert!(!validate(&p).errors.is_empty(), "missing source MM/DD must block");
        p.rows[0].source_date = Some("12-31".into());
        let r = validate(&p);
        assert!(r.errors.is_empty());
        assert_eq!(r.user_supplied_period_rows, 1);
        assert_ne!(r.status, "검산통과");
        p.rows[0].date = Some("2024-12-31".into());
        assert!(!validate(&p).errors.is_empty());
    }
    #[test]
    fn scan_day_year_must_keep_the_statement_together() {
        let mut p = sample();
        let mut other = sample().rows.pop().unwrap();
        p.issuer = "HYUNDAI".into();
        p.scan_date = Some("2026-02-10".into());
        for (r, source, date) in [(&mut p.rows[0], "12-31", "2025-12-31"), (&mut other, "01-05", "2026-01-05")] {
            r.source_date = Some(source.into());
            r.date = Some(date.into());
            r.date_source = Some("scan".into());
        }
        p.rows.push(other);
        let s = validate(&p);
        assert!(!s.errors.iter().any(|e| e.contains("스캔") || e.contains("이용일")), "{:?}", s.errors);
        assert!(s.warnings.iter().any(|w| w.contains("2개 행의 이용일 연도를 스캔")));
        for (source, date) in [("12-31", "2024-12-31"), ("12-31", "2026-12-31"), ("12-30", "2025-12-31")] {
            p.rows[0].source_date = Some(source.into());
            p.rows[0].date = Some(date.into());
            assert!(validate(&p).errors.iter().any(|e| e.contains("스캔")), "{source} {date}");
        }
    }
    #[test]
    fn january_statement_gives_each_row_its_own_year() {
        let mut p = sample();
        p.issuer = "HYUNDAI".into();
        p.rows[0].segment_start_page = Some(1);
        p.rows[0].date_source = Some("user".into());
        p.verified_segments.push(VerifiedSegment {
            start_page: 1,
            statement_month: "2026-01".into(),
            transaction_year: None,
            attestation: true,
        });
        for (source, date, good) in [
            ("12-31", "2025-12-31", true),
            ("01-05", "2026-01-05", true),
            ("12-31", "2026-12-31", false),
            ("01-05", "2025-01-05", false),
        ] {
            p.rows[0].source_date = Some(source.into());
            p.rows[0].date = Some(date.into());
            assert_eq!(validate(&p).errors.is_empty(), good, "{date}");
        }
        assert!(hyundai_mixed_user_segments(&p).is_empty());
    }
    #[test]
    fn ancillary_policy_requires_source_scope_and_evidence() {
        let mut p = sample();
        let r = &mut p.rows[0];
        r.kind = Some("연회비".into());
        r.date_blank_eligible = Some(true);
        r.date_blank_verified = Some(true);
        r.date_blank_evidence = Some("explicit_ancillary_section_visible_blank".into());
        r.statement_scope = Some("synthetic-scope".into());
        r.period_end = Some("2026-01-01".into());
        r.period_end_source = Some("printed_installment_window".into());
        r.date = Some("2026-01-01".into());
        r.date_source = Some("policy_period_end".into());
        r.date_role = Some("ancillary_policy".into());
        r.policy_evidence_date = Some("2026-01-01".into());
        let s = validate(&p);
        assert!(s.errors.is_empty(), "{:?}", s.errors);
        assert_eq!(s.policy_date_rows, 1);
        assert_ne!(s.status, "검산통과");
        p.rows[0].date_blank_verified = Some(false);
        assert!(!validate(&p).errors.is_empty());
    }
    #[test]
    fn max_policy_cannot_cross_card_or_month() {
        let mut p = sample();
        p.rows[0].statement_scope = Some("s".into());
        p.rows[0].date_source = Some("printed".into());
        p.rows[0].date_role = Some("usage".into());
        let mut fee = sample().rows.pop().unwrap();
        fee.kind = Some("연회비".into());
        fee.date_blank_eligible = Some(true);
        fee.date_blank_verified = Some(true);
        fee.date_blank_evidence = Some("explicit_ancillary_section_visible_blank".into());
        fee.statement_scope = Some("s".into());
        fee.date_source = Some("policy_latest_printed".into());
        fee.date_role = Some("ancillary_policy".into());
        fee.policy_evidence_date = fee.date.clone();
        fee.physical_row_id = Some("p1:r2".into());
        p.physical_pages[0].row_ids.push("p1:r2".into());
        p.rows.push(fee);
        p.checks[0].expected = Some(8000);
        p.checks[0].actual = Some(8000);
        p.checks[1].expected = Some(20);
        p.checks[1].actual = Some(20);
        assert!(validate(&p).errors.is_empty());
        p.rows[1].card = Some("9999".into());
        assert!(!validate(&p).errors.is_empty());
    }
    fn nonbilling_sample() -> Parsed {
        serde_json::from_value(serde_json::json!({
          "schema":1,"issuer":"SAMSUNG","layout":"가상","source_page_count":1,"covered_pages":[1],"physical_required_pages":[1],"physical_pages":[{"page":1,"row_ids":["p1:parent","p1:benefit"]}],
          "rows":[{"page":1,"physical_row_id":"p1:parent","statement_month":"2032-06","statement_month_basis":"printed_statement","printed_statement_month":"2032-06","statement_scope":"s1","source":"synthetic-parent","date":"2032-06-01","date_source":"printed","date_role":"usage","merchant":"가상상점","card":"0001","type":"일시불","original_amount":1000,"billed_principal":900,"fee":0,"billed_amount":900},
          {"page":1,"physical_row_id":"p1:benefit","statement_month":"2032-06","statement_month_basis":"printed_statement","printed_statement_month":"2032-06","statement_scope":"s1","source":"synthetic-benefit","linked_source":"synthetic-parent","date":"2032-06-30","date_source":"policy_period_end","date_role":"ancillary_policy","date_blank_eligible":true,"date_blank_verified":true,"date_blank_evidence":"explicit_ancillary_section_visible_blank","period_end":"2032-06-30","period_end_source":"printed_installment_window","policy_evidence_date":"2032-06-30","merchant":"가상상점","card":"0001","type":"혜택차감","benefit_amount":-100,"ancillary_nonbilling_verified":true}],
          "checks":[{"name":"가상 인쇄 원금","expected":900,"actual":900,"ok":true,"metric":"billed_principal"},{"name":"가상 전체 행","expected":2,"actual":2,"ok":true,"metric":"rows"}]})).unwrap()
    }
    #[test]
    fn printed_linked_benefit_does_not_double_bill() {
        let p = nonbilling_sample();
        let s = validate(&p);
        assert!(s.errors.is_empty(), "{:?}", s.errors);
        assert_eq!(s.rows, 2);
        assert_eq!(s.billed_principal_total, Some(900));
        assert_eq!(s.billed_amount_total, Some(900));
        assert_eq!(s.policy_date_rows, 1);
    }
    #[test]
    fn linked_benefit_without_optional_month_keeps_physical_scope() {
        let mut p = nonbilling_sample();
        for row in &mut p.rows {
            row.statement_month=None;
            row.statement_month_basis=None;
            row.printed_statement_month=None;
        }
        let s=validate(&p);
        assert!(s.errors.is_empty(), "{:?}", s.errors);
        assert_eq!(s.policy_date_rows,1);
        assert_eq!(s.billed_principal_total,Some(900));
        // Do not link across a conflicting/mixed month, card or physical scope.
        p.rows[0].statement_month=Some("2032-06".into());
        p.rows[0].statement_month_basis=Some("printed_statement".into());
        p.rows[0].printed_statement_month=Some("2032-06".into());
        assert!(!validate(&p).errors.is_empty());
    }
    #[test]
    fn linked_benefit_scope_and_amount_must_match() {
        let mut p = nonbilling_sample();
        p.rows[1].card = Some("0002".into());
        assert!(!validate(&p).errors.is_empty());
        let mut p = nonbilling_sample();
        p.rows[1].benefit_amount = Some(-99);
        assert!(!validate(&p).errors.is_empty());
        let mut p = nonbilling_sample();
        p.rows[1].billed_amount = Some(-100);
        assert!(!validate(&p).errors.is_empty());
        let mut p = nonbilling_sample();
        p.rows[1].ancillary_nonbilling_verified = Some(false);
        assert!(!validate(&p).errors.is_empty());
    }
}
