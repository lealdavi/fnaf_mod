@echo off
setlocal
cd /d "%~dp0"

if exist "C:\msys64\mingw32\bin\gcc.exe" (
    "C:\msys64\mingw32\bin\gcc.exe" -std=c11 -O2 -Wall -shared -Wl,--kill-at -o dsound.dll dsound_proxy.c dsound_proxy.def -luuid -ldxguid
    if errorlevel 1 (
        echo ERROR: MSYS2 MinGW-w64 gcc failed to build the 32-bit dsound.dll.
        exit /b 1
    )
    echo Built 32-bit dsound.dll with C:\msys64\mingw32\bin\gcc.exe.
    exit /b 0
)

where i686-w64-mingw32-gcc >nul 2>nul
if not errorlevel 1 (
    i686-w64-mingw32-gcc -std=c11 -O2 -Wall -shared -Wl,--kill-at -o dsound.dll dsound_proxy.c dsound_proxy.def -luuid -ldxguid
    if errorlevel 1 (
        echo ERROR: MinGW-w64 failed to build the 32-bit dsound.dll.
        exit /b 1
    )
    echo Built 32-bit dsound.dll with i686-w64-mingw32-gcc.
    exit /b 0
)

where gcc >nul 2>nul
if not errorlevel 1 (
    gcc -m32 -std=c11 -O2 -Wall -shared -Wl,--kill-at -o dsound.dll dsound_proxy.c dsound_proxy.def -luuid -ldxguid
    if not errorlevel 1 (
        echo Built 32-bit dsound.dll with gcc -m32.
        exit /b 0
    )
)

echo ERROR: No supported C compiler was found in PATH.
echo Install MinGW-w64 with i686-w64-mingw32-gcc or 32-bit gcc with -m32 support,
echo then run this script again.
exit /b 1
