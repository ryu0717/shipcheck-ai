"""
Vercel 서버리스 함수 진입점 (FastAPI).

Vercel Python 런타임은 모듈에서 'app' 이름을 탐색한다.
FastAPI app을 여기서 노출한다.
"""

import sys
import os

# backend 디렉토리를 Python 경로에 추가
backend_dir = os.path.dirname(os.path.abspath(__file__))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

from app.main import app  # backend.app.main의 FastAPI app

# Vercel이 'app'을 찾을 수 있도록 모듈 level에서 노출
app = app

# 정적 파일 경로 설정
PUBLIC_DIR = os.path.join(backend_dir, "..", "public")
