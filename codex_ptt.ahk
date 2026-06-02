#Requires AutoHotkey v2.0
#SingleInstance Force
; Hold-to-talk for Codex desktop on Windows.
; Default hotkey: Right Ctrl
; Change HOTKEY_BASE if this key conflicts with your game.

global HOTKEY_BASE := "RControl"
global CODEX_TITLE := "Codex"
global ROOT_DIR := A_ScriptDir
global PYTHON_SCRIPT := ROOT_DIR "\codex_ptt.py"
global PYTHON_EXE := FileExist(ROOT_DIR "\.venv\Scripts\python.exe")
    ? ROOT_DIR "\.venv\Scripts\python.exe"
    : "python"
global STATE := Map(
    "isRecording", false,
    "isBusy", false,
    "holdFile", "",
    "resultFile", "",
    "audioFile", "",
    "previousHwnd", 0,
    "sessionDir", ""
)

if (A_Args.Length && A_Args[1] = "--self-test") {
    ExitApp
}

Hotkey("*" HOTKEY_BASE, StartRecording)
Hotkey("*" HOTKEY_BASE " Up", StopRecording)

TraySetIcon("shell32.dll", 44)

StartRecording(*) {
    global STATE, ROOT_DIR, PYTHON_SCRIPT
    if STATE["isRecording"] || STATE["isBusy"] {
        return
    }

    sessionId := FormatTime(, "yyyyMMdd-HHmmss")
    sessionDir := ROOT_DIR "\runtime\" sessionId
    DirCreate(sessionDir)

    holdFile := sessionDir "\hold.flag"
    resultFile := sessionDir "\result.json"
    audioFile := sessionDir "\audio.wav"
    FileAppend("", holdFile, "UTF-8")

    STATE["previousHwnd"] := WinExist("A")
    STATE["holdFile"] := holdFile
    STATE["resultFile"] := resultFile
    STATE["audioFile"] := audioFile
    STATE["sessionDir"] := sessionDir
    STATE["isRecording"] := true

    quote := Chr(34)
    command := quote PYTHON_EXE quote " " quote PYTHON_SCRIPT quote
        . " --hold-file " quote holdFile quote
        . " --result-file " quote resultFile quote
        . " --audio-file " quote audioFile quote
    Run(A_ComSpec ' /c "' command '"', ROOT_DIR, "Hide")
}

StopRecording(*) {
    global STATE
    if !STATE["isRecording"] {
        return
    }
    STATE["isRecording"] := false
    STATE["isBusy"] := true

    TryDeleteFile(STATE["holdFile"])

    deadline := A_TickCount + 120000
    while !FileExist(STATE["resultFile"]) {
        if A_TickCount > deadline {
            STATE["isBusy"] := false
            TrayTip("Codex PTT", "Timed out waiting for transcription.", "Mute")
            return
        }
        Sleep(200)
    }

    try {
        resultText := FileRead(STATE["resultFile"], "UTF-8")
        if InStr(resultText, '"ok": true') {
            transcript := ExtractJsonString(resultText, "transcript")
            if (transcript = "")
                throw Error("Transcription result was empty.")
            SendToCodex(transcript, STATE["previousHwnd"])
        } else {
            errText := ExtractJsonString(resultText, "error")
            if (errText = "")
                errText := "Unknown transcription error."
            throw Error(errText)
        }
    } catch as err {
        TrayTip("Codex PTT", "Error: " err.Message, "Mute")
    } finally {
        STATE["isBusy"] := false
    }
}

SendToCodex(text, previousHwnd) {
    global CODEX_TITLE
    if !WinExist(CODEX_TITLE) {
        throw Error("Codex window not found.")
    }

    codexHwnd := WinExist(CODEX_TITLE)
    WinActivate(codexHwnd)
    if !WinWaitActive(codexHwnd, , 2) {
        throw Error("Could not activate Codex window.")
    }

    Sleep(150)
    SendText(text)
    Sleep(80)
    Send("{Enter}")

    if previousHwnd && WinExist("ahk_id " previousHwnd) {
        Sleep(100)
        WinActivate(previousHwnd)
    }
}

TryDeleteFile(path) {
    try FileDelete(path)
}

ExtractJsonString(jsonText, keyName) {
    pattern := '"' keyName '":\s*"((?:\\.|[^"\\])*)"'
    if !RegExMatch(jsonText, pattern, &match)
        return ""
    value := match[1]
    value := StrReplace(value, '\"', '"')
    value := StrReplace(value, "\\", "\")
    value := StrReplace(value, "\r", "`r")
    value := StrReplace(value, "\n", "`n")
    value := StrReplace(value, "\t", "`t")
    return value
}
