#Requires AutoHotkey v2.0

^!RButton::
{
    hwnd := WinExist("A")
    if !hwnd
        return
    
    currentTransparency := WinGetTransparent(hwnd)
    
    if (currentTransparency = "")
    {
        WinSetTransparent(220, hwnd)
    }
    else
    {
        WinSetTransparent("Off", hwnd)
    }
    ExitApp
}
