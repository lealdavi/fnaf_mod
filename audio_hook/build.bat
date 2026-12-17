@echo off
setlocal
cd /d "%~dp0"

if exist "C:\msys64\mingw32\bin\g++.exe" (
    "C:\msys64\mingw32\bin\g++.exe" -std=c++11 -O2 -Wall -shared -Wl,--kill-at -o winmm.dll winmm_proxy.cpp winmm_proxy.def
    if errorlevel 1 (
        echo ERROR: MSYS2 MinGW-w64 failed to build the 32-bit winmm.dll.
        exit /b 1
    )
    echo Built 32-bit winmm.dll with C:\msys64\mingw32\bin\g++.exe.
    exit /b 0
)

where i686-w64-mingw32-g++ >nul 2>nul
if not errorlevel 1 (
    i686-w64-mingw32-g++ -std=c++11 -O2 -Wall -shared -Wl,--kill-at -o winmm.dll winmm_proxy.cpp winmm_proxy.def
    if errorlevel 1 (
        echo ERROR: MinGW-w64 failed to build the 32-bit winmm.dll.
        exit /b 1
    )
    echo Built 32-bit winmm.dll with i686-w64-mingw32-g++.
    exit /b 0
)

where g++ >nul 2>nul
if not errorlevel 1 (
    g++ -m32 -std=c++11 -O2 -Wall -shared -Wl,--kill-at -o winmm.dll winmm_proxy.cpp winmm_proxy.def
    if not errorlevel 1 (
        echo Built 32-bit winmm.dll with g++ -m32.
        exit /b 0
    )
)

where cl.exe >nul 2>nul
if not errorlevel 1 (
    cl.exe /nologo /EHsc /O2 /LD winmm_proxy.cpp /link /DEF:winmm_proxy.def /MACHINE:X86 /OUT:winmm.dll
    if errorlevel 1 (
        echo ERROR: MSVC failed to build winmm.dll. Run this from an x86 Native Tools Command Prompt.
        exit /b 1
    )
    echo Built winmm.dll with MSVC. Ensure the compiler prompt targets x86.
    exit /b 0
)

echo ERROR: No supported compiler was found in PATH.
echo Install MinGW-w64 with i686-w64-mingw32-g++, 32-bit g++ with -m32 support,
echo or Visual Studio Build Tools with cl.exe, then run this script again.
exit /b 1
