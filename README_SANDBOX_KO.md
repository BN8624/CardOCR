# Windows Sandbox 개발 수용시험 (빌드 릴리스 패키지 전용)

이 저장소는 실행 파일·모델·릴리스 SHA256SUMS.txt를 포함하지 않는 소스 체크아웃입니다. `sandbox_prepare.ps1`과 `sandbox_bootstrap.cmd`는 검증된 별도 빌드 릴리스에 사용하는 실험용 스크립트입니다. Windows Sandbox 지원 OS/가상화, 사내 승인, 네트워크 미사용 설정을 별도로 확인해야 합니다. Windows에서 실제 실행/네이티브 송신 차단은 아직 독립 검증되지 않았으므로 가상 시험만 허용합니다. Microsoft [Sandbox 설정](https://learn.microsoft.com/en-us/windows/security/application-security/application-isolation/windows-sandbox/windows-sandbox-configure-using-wsb-file) 참고. 실제 자료·사용자의 원본은 저장소/테스트 환경에 넣지 마세요.

준비된 릴리스에는 해시가 고정된 Python 설치·wheel·모델·EXE·synthetic PDF만 포함하고, Sandbox networking/clipboard 비활성화, 입력 read-only, 별도의 빈 출력 폴더만 쓰기를 허용합니다. 소스의 스크립트는 native probe, 정상/불일치/검토필요/연회비 가상 대조를 위한 출발점이지 보안 승인이 아닙니다.
