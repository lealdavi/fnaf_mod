#define _WINMM_
#include <windows.h>
#include <mmsystem.h>

#include <algorithm>
#include <cctype>
#include <cstdint>
#include <cstring>
#include <mutex>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

namespace {

struct PcmWave {
    WAVEFORMATEX format;
    std::vector<BYTE> bytes;
};

struct Replacement {
    std::vector<BYTE> original;
    std::vector<BYTE> replacement;
    WAVEFORMATEX originalFormat;
    WAVEFORMATEX replacementFormat;
    std::string filename;
};

struct HeaderBackup {
    HWAVEOUT device;
    LPSTR data;
    DWORD length;
    std::vector<BYTE> replacement;
};

HMODULE g_realWinmm = nullptr;
INIT_ONCE g_once = INIT_ONCE_STATIC_INIT;
std::mutex g_lock;
std::vector<Replacement> g_replacements;
std::unordered_map<WAVEHDR*, HeaderBackup> g_headers;
std::vector<std::vector<BYTE>> g_memoryWaves;

/* Logging */
static HANDLE g_log = INVALID_HANDLE_VALUE;
static void Log(const char* fmt, ...) {
    if (g_log == INVALID_HANDLE_VALUE) {
        char exe[MAX_PATH] = {0};
        GetModuleFileNameA(NULL, exe, MAX_PATH);
        char *s = strrchr(exe, '\\');
        if (s) { *(s+1) = '\0'; strcat(s, "winmm_proxy.log"); }
        else { strcpy(exe, "C:\\winmm_proxy.log"); }
        g_log = CreateFileA(exe, FILE_APPEND_DATA, FILE_SHARE_READ, NULL,
                            OPEN_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    }
    if (g_log == INVALID_HANDLE_VALUE) return;
    char buf[1024];
    va_list ap;
    va_start(ap, fmt);
    int len = vsnprintf(buf, sizeof(buf), fmt, ap);
    va_end(ap);
    if (len > 0) {
        DWORD w = 0;
        WriteFile(g_log, buf, len, &w, NULL);
    }
}

std::string JoinPath(const std::string& left, const std::string& right) {
    if (left.empty()) return right;
    if (left.back() == '\\' || left.back() == '/') return left + right;
    return left + "\\" + right;
}

std::string ExecutableDirectory() {
    char path[MAX_PATH] = {};
    const DWORD length = GetModuleFileNameA(nullptr, path, MAX_PATH);
    if (length == 0 || length >= MAX_PATH) return std::string();
    std::string result(path, length);
    const std::string::size_type slash = result.find_last_of("\\/");
    return slash == std::string::npos ? std::string() : result.substr(0, slash);
}

bool ReadFileBytes(const std::string& path, std::vector<BYTE>& bytes) {
    HANDLE file = CreateFileA(path.c_str(), GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE,
                              nullptr, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (file == INVALID_HANDLE_VALUE) return false;
    LARGE_INTEGER size;
    bool ok = GetFileSizeEx(file, &size) && size.QuadPart >= 0 &&
              size.QuadPart <= 64 * 1024 * 1024;
    if (ok) {
        bytes.resize(static_cast<size_t>(size.QuadPart));
        DWORD read = 0;
        ok = bytes.empty() ||
             (ReadFile(file, bytes.data(), static_cast<DWORD>(bytes.size()), &read, nullptr) &&
              read == bytes.size());
    }
    CloseHandle(file);
    if (!ok) bytes.clear();
    return ok;
}

bool ParsePcmWave(const BYTE* data, size_t size, PcmWave& result) {
    if (!data || size < 12 || std::memcmp(data, "RIFF", 4) != 0 ||
        std::memcmp(data + 8, "WAVE", 4) != 0) return false;

    bool haveFormat = false;
    bool haveData = false;
    size_t cursor = 12;
    while (cursor + 8 <= size) {
        const BYTE* chunk = data + cursor;
        uint32_t chunkSize = 0;
        std::memcpy(&chunkSize, chunk + 4, sizeof(chunkSize));
        const size_t body = cursor + 8;
        if (chunkSize > size - body) return false;
        if (std::memcmp(chunk, "fmt ", 4) == 0 && chunkSize >= 16) {
            std::memset(&result.format, 0, sizeof(result.format));
            std::memcpy(&result.format, data + body,
                        std::min<size_t>(chunkSize, sizeof(result.format)));
            if (result.format.wFormatTag != WAVE_FORMAT_PCM) return false;
            haveFormat = true;
        } else if (std::memcmp(chunk, "data", 4) == 0) {
            result.bytes.assign(data + body, data + body + chunkSize);
            haveData = true;
        }
        cursor = body + chunkSize + (chunkSize & 1);
    }
    return haveFormat && haveData && !result.bytes.empty();
}

bool SameFormat(const WAVEFORMATEX& a, const WAVEFORMATEX& b) {
    return a.wFormatTag == b.wFormatTag && a.nChannels == b.nChannels &&
           a.nSamplesPerSec == b.nSamplesPerSec && a.wBitsPerSample == b.wBitsPerSample;
}

void Append16(std::vector<BYTE>& bytes, WORD value) {
    bytes.push_back(static_cast<BYTE>(value));
    bytes.push_back(static_cast<BYTE>(value >> 8));
}

void Append32(std::vector<BYTE>& bytes, DWORD value) {
    for (unsigned int shift = 0; shift != 32; shift += 8)
        bytes.push_back(static_cast<BYTE>(value >> shift));
}

std::vector<BYTE> MakePcmWave(const WAVEFORMATEX& format,
                              const std::vector<BYTE>& pcm) {
    std::vector<BYTE> wave;
    const size_t paddedSize = pcm.size() + (pcm.size() & 1);
    if (paddedSize > 0xffffffffu - 36) return wave;
    wave.reserve(44 + paddedSize);
    wave.insert(wave.end(), {'R', 'I', 'F', 'F'});
    Append32(wave, static_cast<DWORD>(36 + paddedSize));
    wave.insert(wave.end(), {'W', 'A', 'V', 'E', 'f', 'm', 't', ' '});
    Append32(wave, 16);
    Append16(wave, format.wFormatTag);
    Append16(wave, format.nChannels);
    Append32(wave, format.nSamplesPerSec);
    Append32(wave, format.nAvgBytesPerSec);
    Append16(wave, format.nBlockAlign);
    Append16(wave, format.wBitsPerSample);
    wave.insert(wave.end(), {'d', 'a', 't', 'a'});
    Append32(wave, static_cast<DWORD>(pcm.size()));
    wave.insert(wave.end(), pcm.begin(), pcm.end());
    if (pcm.size() & 1) wave.push_back(0);
    return wave;
}

std::string Lower(std::string value) {
    std::transform(value.begin(), value.end(), value.begin(),
                   [](unsigned char ch) { return static_cast<char>(std::tolower(ch)); });
    return value;
}

bool EndsWithWav(const std::string& path) {
    const std::string lower = Lower(path);
    return lower.size() >= 4 && lower.compare(lower.size() - 4, 4, ".wav") == 0;
}

void AddBackupWave(const std::string& gameDir, const std::string& backupDir,
                   const std::string& fullPath) {
    std::string relative = fullPath.substr(backupDir.size());
    while (!relative.empty() && (relative[0] == '\\' || relative[0] == '/'))
        relative.erase(relative.begin());
    std::replace(relative.begin(), relative.end(), '/', '\\');

    // Backup layouts may preserve the original game-relative path directly or
    // nest it under a directory such as "files". Match the suffix beginning
    // at "sounds" where possible; otherwise use the WAV's basename.
    const std::string lower = Lower(relative);
    const std::string marker = "sounds\\";
    const std::string::size_type at = lower.find(marker);
    if (at != std::string::npos) relative = relative.substr(at);
    else {
        const std::string::size_type slash = relative.find_last_of("\\/");
        relative = "sounds\\" +
                   (slash == std::string::npos ? relative : relative.substr(slash + 1));
    }

    std::vector<BYTE> originalFile;
    std::vector<BYTE> replacementFile;
    PcmWave originalWave = {};
    PcmWave replacementWave = {};
    if (!ReadFileBytes(fullPath, originalFile) ||
        !ParsePcmWave(originalFile.data(), originalFile.size(), originalWave)) return;
    if (!ReadFileBytes(JoinPath(gameDir, relative), replacementFile) ||
        !ParsePcmWave(replacementFile.data(), replacementFile.size(), replacementWave) ||
        !SameFormat(originalWave.format, replacementWave.format)) return;

    Replacement item;
    item.original.swap(originalWave.bytes);
    item.replacement.swap(replacementWave.bytes);
    item.originalFormat = originalWave.format;
    item.replacementFormat = replacementWave.format;
    item.filename = relative;
    g_replacements.push_back(std::move(item));
    
    Log("Loaded substitution: %s (%u bytes -> %u bytes)\n", 
        relative.c_str(), 
        (unsigned)g_replacements.back().original.size(),
        (unsigned)g_replacements.back().replacement.size());
}

void ScanBackup(const std::string& gameDir, const std::string& backupDir,
                const std::string& directory) {
    const std::string pattern = JoinPath(directory, "*");
    WIN32_FIND_DATAA entry;
    HANDLE find = FindFirstFileA(pattern.c_str(), &entry);
    if (find == INVALID_HANDLE_VALUE) return;
    do {
        if (std::strcmp(entry.cFileName, ".") == 0 ||
            std::strcmp(entry.cFileName, "..") == 0) continue;
        const std::string path = JoinPath(directory, entry.cFileName);
        if (entry.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) {
            ScanBackup(gameDir, backupDir, path);
        } else if (EndsWithWav(entry.cFileName)) {
            AddBackupWave(gameDir, backupDir, path);
        }
    } while (FindNextFileA(find, &entry));
    FindClose(find);
}

BOOL CALLBACK InitializeProxy(PINIT_ONCE, PVOID, PVOID*) {
    Log("=== winmm_proxy: InitializeProxy called ===\n");
    char systemDir[MAX_PATH] = {};
    const UINT length = GetSystemDirectoryA(systemDir, MAX_PATH);
    if (length && length < MAX_PATH) {
        std::string realPath(systemDir, length);
        realPath = JoinPath(realPath, "winmm.dll");
        g_realWinmm = LoadLibraryA(realPath.c_str());
        Log("Loaded real winmm.dll from %s (handle=%p)\n", realPath.c_str(), g_realWinmm);
    }

    const std::string gameDir = ExecutableDirectory();
    Log("Executable directory: %s\n", gameDir.c_str());
    if (!gameDir.empty()) {
        const std::string backupDir = JoinPath(gameDir, ".fnaf-mod-backup");
        const std::string manifest = JoinPath(backupDir, "manifest.json");
        const DWORD attributes = GetFileAttributesA(manifest.c_str());
        Log("Checking backup dir: %s (manifest attributes=%u)\n", backupDir.c_str(), attributes);
        if (attributes != INVALID_FILE_ATTRIBUTES &&
            !(attributes & FILE_ATTRIBUTE_DIRECTORY)) {
            Log("Scanning backup directory for WAV files...\n");
            ScanBackup(gameDir, backupDir, backupDir);
            g_memoryWaves.resize(g_replacements.size());
            Log("Total substitutions loaded: %u\n", (unsigned)g_replacements.size());
        } else {
            Log("Backup manifest not found or is directory\n");
        }
    }
    return TRUE;
}

void EnsureInitialized() {
    InitOnceExecuteOnce(&g_once, InitializeProxy, nullptr, nullptr);
}

FARPROC RealProc(const char* name) {
    EnsureInitialized();
    return g_realWinmm ? GetProcAddress(g_realWinmm, name) : nullptr;
}

void RestoreHeader(WAVEHDR* header, bool release) {
    auto found = g_headers.find(header);
    if (found == g_headers.end()) return;
    header->lpData = found->second.data;
    header->dwBufferLength = found->second.length;
    if (release) g_headers.erase(found);
}

bool ReplacePcmHeader(HWAVEOUT device, WAVEHDR* header) {
    if (!header || !header->lpData || !header->dwBufferLength) return false;
    const BYTE* data = reinterpret_cast<const BYTE*>(header->lpData);
    for (const Replacement& item : g_replacements) {
        if (item.original.size() != header->dwBufferLength ||
            std::memcmp(data, item.original.data(), item.original.size()) != 0) continue;
        HeaderBackup backup;
        backup.device = device;
        backup.data = header->lpData;
        backup.length = header->dwBufferLength;
        backup.replacement = item.replacement;
        header->lpData = reinterpret_cast<LPSTR>(backup.replacement.data());
        header->dwBufferLength = static_cast<DWORD>(backup.replacement.size());
        g_headers[header] = std::move(backup);
        // std::vector's move preserves its allocation on supported C++11 STL
        // implementations; point at the stored allocation explicitly.
        HeaderBackup& stored = g_headers[header];
        header->lpData = reinterpret_cast<LPSTR>(stored.replacement.data());
        return true;
    }
    return false;
}

const BYTE* FindMemoryReplacement(const void* source) {
    if (!source) return nullptr;
    EnsureInitialized();

    const BYTE* bytes = static_cast<const BYTE*>(source);
    if (std::memcmp(bytes, "RIFF", 4) != 0 ||
        std::memcmp(bytes + 8, "WAVE", 4) != 0) return nullptr;
    uint32_t riffSize = 0;
    std::memcpy(&riffSize, bytes + 4, sizeof(riffSize));
    const size_t waveSize = static_cast<size_t>(riffSize) + 8;
    if (waveSize < 12 || waveSize > 64 * 1024 * 1024) return nullptr;
    PcmWave input = {};
    if (!ParsePcmWave(bytes, waveSize, input)) return nullptr;

    std::lock_guard<std::mutex> guard(g_lock);
    for (size_t i = 0; i < g_replacements.size(); ++i) {
        const Replacement& item = g_replacements[i];
        if (input.bytes.size() != item.original.size() ||
            std::memcmp(input.bytes.data(), item.original.data(), item.original.size()) != 0)
            continue;
        if (g_memoryWaves[i].empty())
            g_memoryWaves[i] = MakePcmWave(item.replacementFormat, item.replacement);
        if (g_memoryWaves[i].empty()) return nullptr;
        return g_memoryWaves[i].data();
    }
    return nullptr;
}

} // namespace

extern "C" {

MMRESULT WINAPI waveOutOpen(LPHWAVEOUT out, UINT device, LPCWAVEFORMATEX format,
                            DWORD_PTR callback, DWORD_PTR instance, DWORD flags) {
    typedef MMRESULT (WINAPI *Fn)(LPHWAVEOUT, UINT, LPCWAVEFORMATEX, DWORD_PTR, DWORD_PTR, DWORD);
    Fn fn = reinterpret_cast<Fn>(RealProc("waveOutOpen"));
    Log("waveOutOpen: device=%u, format=%p\n", device, format);
    if (format) {
        Log("  format: tag=%u, ch=%u, rate=%u, bits=%u\n", 
            format->wFormatTag, format->nChannels, format->nSamplesPerSec, format->wBitsPerSample);
    }
    return fn ? fn(out, device, format, callback, instance, flags) : MMSYSERR_NODRIVER;
}

MMRESULT WINAPI waveOutWrite(HWAVEOUT out, LPWAVEHDR header, UINT size) {
    typedef MMRESULT (WINAPI *Fn)(HWAVEOUT, LPWAVEHDR, UINT);
    Fn fn = reinterpret_cast<Fn>(RealProc("waveOutWrite"));
    return fn ? fn(out, header, size) : MMSYSERR_NODRIVER;
}

MMRESULT WINAPI waveOutPrepareHeader(HWAVEOUT out, LPWAVEHDR header, UINT size) {
    typedef MMRESULT (WINAPI *Fn)(HWAVEOUT, LPWAVEHDR, UINT);
    Fn fn = reinterpret_cast<Fn>(RealProc("waveOutPrepareHeader"));
    if (!fn) return MMSYSERR_NODRIVER;
    EnsureInitialized();
    std::lock_guard<std::mutex> guard(g_lock);
    Log("waveOutPrepareHeader: header=%p, bufferLength=%u\n", header, header ? header->dwBufferLength : 0);
    bool replaced = ReplacePcmHeader(out, header);
    if (replaced) {
        Log("  -> REPLACED audio data for header %p\n", header);
    }
    const MMRESULT result = fn(out, header, size);
    if (result != MMSYSERR_NOERROR) RestoreHeader(header, true);
    return result;
}

MMRESULT WINAPI waveOutUnprepareHeader(HWAVEOUT out, LPWAVEHDR header, UINT size) {
    typedef MMRESULT (WINAPI *Fn)(HWAVEOUT, LPWAVEHDR, UINT);
    Fn fn = reinterpret_cast<Fn>(RealProc("waveOutUnprepareHeader"));
    if (!fn) return MMSYSERR_NODRIVER;
    std::lock_guard<std::mutex> guard(g_lock);
    const MMRESULT result = fn(out, header, size);
    if (result == MMSYSERR_NOERROR) RestoreHeader(header, true);
    return result;
}

MMRESULT WINAPI waveOutReset(HWAVEOUT out) {
    typedef MMRESULT (WINAPI *Fn)(HWAVEOUT);
    Fn fn = reinterpret_cast<Fn>(RealProc("waveOutReset"));
    return fn ? fn(out) : MMSYSERR_NODRIVER;
}

MMRESULT WINAPI waveOutClose(HWAVEOUT out) {
    typedef MMRESULT (WINAPI *Fn)(HWAVEOUT);
    Fn fn = reinterpret_cast<Fn>(RealProc("waveOutClose"));
    if (!fn) return MMSYSERR_NODRIVER;
    const MMRESULT result = fn(out);
    if (result == MMSYSERR_NOERROR) {
        std::lock_guard<std::mutex> guard(g_lock);
        for (auto it = g_headers.begin(); it != g_headers.end();) {
            if (it->second.device != out) {
                ++it;
                continue;
            }
            WAVEHDR* header = it->first;
            header->lpData = it->second.data;
            header->dwBufferLength = it->second.length;
            it = g_headers.erase(it);
        }
    }
    return result;
}

MMRESULT WINAPI waveOutGetVolume(HWAVEOUT out, LPDWORD volume) {
    typedef MMRESULT (WINAPI *Fn)(HWAVEOUT, LPDWORD);
    Fn fn = reinterpret_cast<Fn>(RealProc("waveOutGetVolume"));
    return fn ? fn(out, volume) : MMSYSERR_NODRIVER;
}

MMRESULT WINAPI waveOutSetVolume(HWAVEOUT out, DWORD volume) {
    typedef MMRESULT (WINAPI *Fn)(HWAVEOUT, DWORD);
    Fn fn = reinterpret_cast<Fn>(RealProc("waveOutSetVolume"));
    return fn ? fn(out, volume) : MMSYSERR_NODRIVER;
}

BOOL WINAPI PlaySoundA(LPCSTR sound, HMODULE module, DWORD flags) {
    typedef BOOL (WINAPI *Fn)(LPCSTR, HMODULE, DWORD);
    Fn fn = reinterpret_cast<Fn>(RealProc("PlaySoundA"));
    if (fn && sound && (flags & SND_MEMORY)) {
        const BYTE* replacement = FindMemoryReplacement(sound);
        if (replacement) return fn(reinterpret_cast<LPCSTR>(replacement), module, flags);
    }
    return fn ? fn(sound, module, flags) : FALSE;
}

BOOL WINAPI PlaySoundW(LPCWSTR sound, HMODULE module, DWORD flags) {
    typedef BOOL (WINAPI *Fn)(LPCWSTR, HMODULE, DWORD);
    Fn fn = reinterpret_cast<Fn>(RealProc("PlaySoundW"));
    if (fn && sound && (flags & SND_MEMORY)) {
        const BYTE* replacement = FindMemoryReplacement(sound);
        if (replacement) return fn(reinterpret_cast<LPCWSTR>(replacement), module, flags);
    }
    return fn ? fn(sound, module, flags) : FALSE;
}

BOOL WINAPI sndPlaySoundA(LPCSTR sound, UINT flags) {
    typedef BOOL (WINAPI *Fn)(LPCSTR, UINT);
    Fn fn = reinterpret_cast<Fn>(RealProc("sndPlaySoundA"));
    if (fn && sound && (flags & SND_MEMORY)) {
        const BYTE* replacement = FindMemoryReplacement(sound);
        if (replacement) return fn(reinterpret_cast<LPCSTR>(replacement), flags);
    }
    return fn ? fn(sound, flags) : FALSE;
}

BOOL WINAPI sndPlaySoundW(LPCWSTR sound, UINT flags) {
    typedef BOOL (WINAPI *Fn)(LPCWSTR, UINT);
    Fn fn = reinterpret_cast<Fn>(RealProc("sndPlaySoundW"));
    if (fn && sound && (flags & SND_MEMORY)) {
        const BYTE* replacement = FindMemoryReplacement(sound);
        if (replacement) return fn(reinterpret_cast<LPCWSTR>(replacement), flags);
    }
    return fn ? fn(sound, flags) : FALSE;
}

DWORD WINAPI timeGetTime(void) {
    typedef DWORD (WINAPI *Fn)(void);
    Fn fn = reinterpret_cast<Fn>(RealProc("timeGetTime"));
    return fn ? fn() : 0;
}

MMRESULT WINAPI timeBeginPeriod(UINT period) {
    typedef MMRESULT (WINAPI *Fn)(UINT);
    Fn fn = reinterpret_cast<Fn>(RealProc("timeBeginPeriod"));
    return fn ? fn(period) : TIMERR_NOCANDO;
}

MMRESULT WINAPI timeEndPeriod(UINT period) {
    typedef MMRESULT (WINAPI *Fn)(UINT);
    Fn fn = reinterpret_cast<Fn>(RealProc("timeEndPeriod"));
    return fn ? fn(period) : TIMERR_NOCANDO;
}

MMRESULT WINAPI timeSetEvent(UINT delay, UINT resolution, LPTIMECALLBACK callback,
                             DWORD_PTR user, UINT eventFlags) {
    typedef MMRESULT (WINAPI *Fn)(UINT, UINT, LPTIMECALLBACK, DWORD_PTR, UINT);
    Fn fn = reinterpret_cast<Fn>(RealProc("timeSetEvent"));
    return fn ? fn(delay, resolution, callback, user, eventFlags) : 0;
}

MMRESULT WINAPI timeKillEvent(UINT timerId) {
    typedef MMRESULT (WINAPI *Fn)(UINT);
    Fn fn = reinterpret_cast<Fn>(RealProc("timeKillEvent"));
    return fn ? fn(timerId) : TIMERR_NOCANDO;
}

MCIERROR WINAPI mciSendCommandW(MCIDEVICEID deviceId, UINT command,
                                DWORD_PTR flags, DWORD_PTR parameters) {
    typedef MCIERROR (WINAPI *Fn)(MCIDEVICEID, UINT, DWORD_PTR, DWORD_PTR);
    Fn fn = reinterpret_cast<Fn>(RealProc("mciSendCommandW"));
    return fn ? fn(deviceId, command, flags, parameters) : MCIERR_DRIVER_INTERNAL;
}

MCIERROR WINAPI mciSendCommandA(MCIDEVICEID deviceId, UINT command,
                                DWORD_PTR flags, DWORD_PTR parameters) {
    typedef MCIERROR (WINAPI *Fn)(MCIDEVICEID, UINT, DWORD_PTR, DWORD_PTR);
    Fn fn = reinterpret_cast<Fn>(RealProc("mciSendCommandA"));
    return fn ? fn(deviceId, command, flags, parameters) : MCIERR_DRIVER_INTERNAL;
}

MMRESULT WINAPI joyGetPosEx(UINT id, LPJOYINFOEX info) {
    typedef MMRESULT (WINAPI *Fn)(UINT, LPJOYINFOEX);
    Fn fn = reinterpret_cast<Fn>(RealProc("joyGetPosEx"));
    return fn ? fn(id, info) : MMSYSERR_NODRIVER;
}

MMRESULT WINAPI joyGetDevCapsA(UINT_PTR id, LPJOYCAPSA caps, UINT size) {
    typedef MMRESULT (WINAPI *Fn)(UINT_PTR, LPJOYCAPSA, UINT);
    Fn fn = reinterpret_cast<Fn>(RealProc("joyGetDevCapsA"));
    return fn ? fn(id, caps, size) : MMSYSERR_NODRIVER;
}

MMRESULT WINAPI joyGetDevCapsW(UINT_PTR id, LPJOYCAPSW caps, UINT size) {
    typedef MMRESULT (WINAPI *Fn)(UINT_PTR, LPJOYCAPSW, UINT);
    Fn fn = reinterpret_cast<Fn>(RealProc("joyGetDevCapsW"));
    return fn ? fn(id, caps, size) : MMSYSERR_NODRIVER;
}

} // extern "C"

BOOL WINAPI DllMain(HINSTANCE, DWORD, LPVOID) {
    return TRUE;
}
