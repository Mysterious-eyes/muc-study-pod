"""运行配置：来自环境变量；项目根目录有 .env 文件时先读入它（环境变量优先）。"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PLATFORM_NAME = '民大智学舱'


def _load_dotenv(path: Path) -> None:
    """读取项目根目录的 .env（KEY=VALUE，# 开头为注释）。已经设置的环境变量优先，不会被 .env 覆盖。"""
    if not path.is_file():
        return
    for line in path.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in '"\'':
            value = value[1:-1]
        if key and key not in os.environ:
            os.environ[key] = value


if os.environ.get('STUDYPOD_DOTENV', '1') != '0':  # 测试时设为 0，免得本机 .env 里的模型密钥被测试用上
    _load_dotenv(ROOT / '.env')


def _list(name: str, default: str) -> list[str]:
    return [s.strip() for s in os.environ.get(name, default).split(',') if s.strip()]


@dataclass
class Settings:
    data_dir: Path = field(default_factory=lambda: Path(os.environ.get('STUDYPOD_DATA', ROOT / 'data')).resolve())
    host: str = os.environ.get('STUDYPOD_HOST', '127.0.0.1')
    port: int = int(os.environ.get('STUDYPOD_PORT', '8780'))
    public_origin: str = os.environ.get('STUDYPOD_PUBLIC_ORIGIN', '')
    modules: list[str] = field(default_factory=lambda: _list('STUDYPOD_MODULES', 'notices,schedule,utilities,weather,papers,agent,knowledge,alerts'))
    # 抓取：默认每 120 分钟一次；设为 0 只在手动刷新时抓
    crawl_minutes: int = int(os.environ.get('STUDYPOD_CRAWL_MINUTES', '120'))
    crawl_on_start: bool = os.environ.get('STUDYPOD_CRAWL_ON_START', '1') == '1'
    # 模型：任何 OpenAI 兼容接口（DeepSeek、通义千问、Kimi、智谱……）
    llm_base_url: str = os.environ.get('STUDYPOD_LLM_BASE_URL', '').rstrip('/')
    llm_api_key: str = os.environ.get('STUDYPOD_LLM_API_KEY', '')
    llm_model: str = os.environ.get('STUDYPOD_LLM_MODEL', '')
    # PaperNest 嵌入时启用的功能；精简掉的功能前端也不会出现
    papernest_features: list[str] = field(default_factory=lambda: _list(
        'STUDYPOD_PAPERNEST_FEATURES', 'discover,search,classics,library,reader,notes,study,courses,directions,settings,jobs'))

    def __post_init__(self):
        self.data_dir.mkdir(parents=True, exist_ok=True)

    @property
    def db_path(self) -> Path:
        return self.data_dir / 'studypod.sqlite3'

    @property
    def allowed_origins(self) -> set[str]:
        origins = {f'http://{h}:{p}' for h in ('127.0.0.1', 'localhost') for p in (self.port, 5173)}
        if self.public_origin:
            origins.add(self.public_origin.rstrip('/'))
        return origins
