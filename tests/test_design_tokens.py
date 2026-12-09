"""设计变量：网页版和小程序共用 design/tokens.json，生成的文件必须是最新的，样式里不能再写死颜色。"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
node = shutil.which('node')


def run(*args):
    return subprocess.run([node, 'scripts/sync-tokens.mjs', *args], cwd=ROOT, capture_output=True, text=True, timeout=60)


@pytest.mark.skipif(not node, reason='需要 Node.js')
def test_generated_tokens_are_up_to_date():
    r = run('--check')
    assert r.returncode == 0, r.stderr  # 改了 design/tokens.json 后要运行 node scripts/sync-tokens.mjs


@pytest.mark.skipif(not node, reason='需要 Node.js')
def test_no_hard_coded_colours_in_web_or_miniprogram():
    r = run('--audit')
    assert '没有写死的颜色，也没有未定义的变量' in r.stdout, r.stdout  # 新写的样式请改用 --sp-* 变量


@pytest.mark.skipif(not node, reason='需要 Node.js')
def test_miniprogram_static_check():
    r = subprocess.run([node, 'scripts/check-miniprogram.mjs'], cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr


def test_both_platforms_use_the_shared_tokens():
    tokens = json.loads((ROOT / 'design/tokens.json').read_text(encoding='utf-8'))
    assert {'palette', 'role', 'course', 'size', 'shadow', 'font'} <= set(tokens)
    styles = (ROOT / 'web/src/styles.css').read_text(encoding='utf-8')
    assert ':root {' not in styles  # 网页版的变量只来自生成的 tokens.css
    assert "import './tokens.css';" in (ROOT / 'web/src/main.tsx').read_text(encoding='utf-8')
    assert '@import "styles/tokens.wxss";' in (ROOT / 'miniprogram/app.wxss').read_text(encoding='utf-8')
    web, mini = (ROOT / 'web/src/tokens.css').read_text(encoding='utf-8'), (ROOT / 'miniprogram/styles/tokens.wxss').read_text(encoding='utf-8')
    for name in list(tokens['palette']) + [k for k in tokens['role'] if not k.startswith('$')]:
        assert f'--sp-{name}:' in web and f'--sp-{name}:' in mini, name  # 两端的变量名一一对应
