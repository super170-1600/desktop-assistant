import json, subprocess
from pathlib import Path
root = Path(__file__).resolve().parents[1]
exe = root / 'vendor/DeskBox/src/DeskBox/bin/Debug/net10.0-windows10.0.22621.0/DeskBox.ThumbnailProxy.exe'
result = subprocess.run([str(exe), '--self-test'], capture_output=True, timeout=30)
assert result.returncode == 0, result.stderr.decode(errors='replace')
assert result.stdout[:2] == b'BM', 'Native proxy did not return a bitmap'
(root / '.deskbox-cutover/proxy-self-test.bmp').write_bytes(result.stdout)
result = subprocess.run([str(exe), '--icon-only', str(root / 'run-deskbox.bat'), '96'], capture_output=True, timeout=30)
assert result.returncode == 0, result.stderr.decode(errors='replace')
assert result.stdout[:2] == b'BM', 'Real shell icon extraction failed'
(root / '.deskbox-cutover/proxy-file-icon.bmp').write_bytes(result.stdout)
print(json.dumps({'native_self_test': 'passed', 'real_shell_icon_extraction': 'passed', 'bitmap_bytes': len(result.stdout)}))
