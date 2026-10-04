import ctypes, json
from pathlib import Path
root=Path(__file__).resolve().parents[1]
dll=ctypes.WinDLL(str(root/'vendor/DeskBox/src/DeskBox/bin/Debug/net10.0-windows10.0.22621.0/EverythingSdk.dll'))
dll.Everything_SetSearchW.argtypes=[ctypes.c_wchar_p]
dll.Everything_SetSearchW('path:"'+str(root)+'" run-deskbox.bat')
dll.Everything_SetMax(10)
assert dll.Everything_QueryW(1), f'Everything IPC error: {dll.Everything_GetLastError()}'
count=dll.Everything_GetNumResults()
assert count > 0, 'Expected project launcher not found in index'
print(json.dumps({'everything_ipc':'passed','known_project_file_found':True,'results':count}))
dll.Everything_CleanUp()
