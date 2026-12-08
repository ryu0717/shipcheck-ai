"""FastAPI 애플리케이션 진입점."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api.health import router as health_router
from .api.analyze import router as analyze_router
from .api.recalculate import router as recalculate_router
from .api.report import router as report_router
from .api.matching import router as matching_router
from .api.engineering_review import router as engineering_review_router

app = FastAPI(
    title="ShipCheck AI Backend",
    description="AI 기반 선박 설계자료 정합성 자동 검토 시스템 백엔드",
    version="0.1.0",
)

# CORS 설정 (프론트엔드 연동용)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # 개발 환경. 프로덕션에서는 특정 도메인으로 제한
    allow_methods=["*"],
    allow_headers=["*"],
)

# 라우터 등록
app.include_router(health_router, prefix="/api")
app.include_router(analyze_router, prefix="/api")
app.include_router(recalculate_router, prefix="/api")
app.include_router(report_router, prefix="/api")
app.include_router(matching_router, prefix="/api")
app.include_router(engineering_review_router, prefix="/api")

# 프론트엔드 정적 파일 서빙 (개발 환경)
import os as _os
from fastapi.staticfiles import StaticFiles as _StaticFiles
from fastapi.responses import FileResponse as _FileResponse

_frontend_dir = _os.path.abspath(_os.path.join(_os.path.dirname(__file__), '..', '..', 'frontend', 'dist'))
if _os.path.exists(_frontend_dir):
    # assets 디렉토리 서빙 (JS, CSS 등)
    _assets_dir = _os.path.join(_frontend_dir, 'assets')
    if _os.path.exists(_assets_dir):
        app.mount('/assets', _StaticFiles(directory=_assets_dir), name='frontend_assets')

    # SPA fallback: 모든 경로를 index.html로 서빙
    from fastapi import HTTPException as _HTTPException

    @app.get("/{full_path:path}")
    async def _serve_spa(full_path: str):
        if full_path.startswith("api/"):
            raise _HTTPException(status_code=404)
        return _FileResponse(_os.path.join(_frontend_dir, 'index.html'))


# Vercel 라우팅용 /health 엔드포인트 (앞단 라우팅과 호환)
from .api.health import health_check as _health_check_endpoint
app.get("/health")(_health_check_endpoint)
