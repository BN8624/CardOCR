@echo off
setlocal
cd /d "%~dp0"
where cargo >nul 2>nul || (echo Install official Rust stable toolchain and required build tools first. & pause & exit /b 1)
cargo build --manifest-path src\core\Cargo.toml --release --locked || (echo Build failed. & pause & exit /b 1)
copy /y src\core\target\release\cardocr-core.exe cardocr-core.exe
pause
