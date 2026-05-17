Option Explicit

Dim shell, fso, appDir, fallbackDir, scriptPath, pythonwPath, logPath, command
Dim logFile, message

Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")

appDir = fso.GetParentFolderName(WScript.ScriptFullName)
scriptPath = fso.BuildPath(appDir, "desktop-assistant.py")

If Not fso.FileExists(scriptPath) Then
    fallbackDir = "C:\Users\73161\Desktop\programming\desktop-assistant"
    scriptPath = fso.BuildPath(fallbackDir, "desktop-assistant.py")
    If fso.FileExists(scriptPath) Then
        appDir = fallbackDir
    End If
End If

If Not fso.FileExists(scriptPath) Then
    MsgBox "desktop-assistant.py not found." & vbCrLf & scriptPath, vbExclamation, "Desktop Assistant"
    WScript.Quit 1
End If

pythonwPath = shell.ExpandEnvironmentStrings("%LOCALAPPDATA%") & "\Programs\Python\Python311\pythonw.exe"
If Not fso.FileExists(pythonwPath) Then
    MsgBox "Python not found:" & vbCrLf & pythonwPath, vbExclamation, "Desktop Assistant"
    WScript.Quit 1
End If

logPath = fso.BuildPath(appDir, "desktop-assistant-error.log")
If fso.FileExists(logPath) Then
    fso.DeleteFile logPath, True
End If

shell.CurrentDirectory = appDir
command = """" & pythonwPath & """ """ & scriptPath & """"
shell.Run command, 0, False

WScript.Sleep 2500
If fso.FileExists(logPath) Then
    Set logFile = fso.OpenTextFile(logPath, 1, False)
    message = logFile.ReadAll
    logFile.Close
    MsgBox "desktop-assistant failed to start." & vbCrLf & vbCrLf & message, vbExclamation, "Desktop Assistant"
End If
