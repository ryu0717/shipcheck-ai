"""서버 설정 및 환경 변수 관리."""

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """서버 환경 설정."""

    # Solar Pro 4 API 키 (서버 환경 변수에서 설정)
    solar_pro4_api_key: str = ""

    # 파일 업로드 제한 (바이트 단위)
    max_upload_size_bytes: int = 4 * 1024 * 1024  # 4MB

    # 허용 파일 확장자
    allowed_excel_extensions: list[str] = ["xlsx"]
    allowed_pdf_extensions: list[str] = ["pdf"]

    # 매칭 관련 설정
    # 규칙 기반 매칭의 최소 증거 수 (식별 정보 일치 항목 수)
    rule_match_min_evidence: int = 1

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        extra = "ignore"


settings = Settings()
