/*
 * Diagnostic + transformation proxy for dsound.dll (32-bit, C version).
 * Logs DirectSound activity to <exe dir>\dsound_proxy.log and forwards
 * every call to the real C:\Windows\System32 (SysWOW64) dsound.dll.
 * Optional runtime audio processing, configured by transform_mode.txt and
 * swap_*.bin next to the game executable:
 *   - swap_stereo / invert / unreliable (composite global profile mode)
 *   - full buffer substitution from swap_<size>.bin
 */

#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <mmsystem.h>
#define CINTERFACE
#include <dsound.h>

#include <math.h>
#include <stdio.h>
#include <string.h>

/* ---------------------------------------------------------------------------
 * Logging
 * --------------------------------------------------------------------------- */

static HANDLE g_log = INVALID_HANDLE_VALUE;
static char g_logPath[MAX_PATH] = {0};
static BOOL g_logPathInit = FALSE;

static void EnsureLogPath(void) {
    if (g_logPathInit) return;
    g_logPathInit = TRUE;
    char exe[MAX_PATH] = {0};
    DWORD n = GetModuleFileNameA(NULL, exe, MAX_PATH);
    if (n && n < MAX_PATH) {
        char *s = strrchr(exe, '\\');
        if (!s) s = strrchr(exe, '/');
        if (s) {
            size_t len = (size_t)(s - exe);
            if (len + 22 > sizeof(g_logPath)) len = sizeof(g_logPath) - 22;
            memcpy(g_logPath, exe, len);
            g_logPath[len] = '\0';
            strcat(g_logPath, "\\dsound_proxy.log");
        } else {
            strcpy(g_logPath, "C:\\dsound_proxy.log");
        }
    } else {
        strcpy(g_logPath, "C:\\dsound_proxy.log");
    }
}

static void Log(const char* fmt, ...) {
    EnsureLogPath();
    char buf[1024];
    va_list ap;
    va_start(ap, fmt);
    int len = vsnprintf(buf, sizeof(buf), fmt, ap);
    va_end(ap);
    if (len < 0) return;
    if ((size_t)len >= sizeof(buf)) len = (int)sizeof(buf) - 1;

    if (g_log == INVALID_HANDLE_VALUE) {
        g_log = CreateFileA(g_logPath, FILE_APPEND_DATA,
                            FILE_SHARE_READ | FILE_SHARE_WRITE, NULL,
                            OPEN_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
        if (g_log == INVALID_HANDLE_VALUE) return;
    }
    DWORD written = 0;
    WriteFile(g_log, buf, (DWORD)len, &written, NULL);
}

/* ---------------------------------------------------------------------------
 * Diagnostics
 * --------------------------------------------------------------------------- */

/* Fingerprint capture: diagnostic-only. When enabled, the proxy hashes the
 * first bytes of each sound written at offset 0, logs "NEW SOUND EVENT"
 * entries and dumps fingerprint_<size>_<hash>.bin files next to the game exe.
 * Disabled by default: it does synchronous file writes on the audio path and
 * no runtime feature depends on it. Set to 1 to re-enable for investigations. */
#define FINGERPRINT_CAPTURE_ENABLED 0

/* ---------------------------------------------------------------------------
 * Audio substitution state
 * --------------------------------------------------------------------------- */

#define MAX_SUBSTITUTIONS 16
#define MAX_TRANSFORMATIONS 16

typedef enum {
    TRANSFORM_NONE = 0,
    TRANSFORM_SWAP_STEREO = 1,
    TRANSFORM_INVERT = 2,
    TRANSFORM_UNRELIABLE = 3
} TransformMode;

typedef struct {
    DWORD bufferSize;
    BYTE* data;
    DWORD dataSize;
} SubstitutionEntry;

typedef struct {
    DWORD bufferSize;
    TransformMode mode;
} TransformationEntry;

static SubstitutionEntry g_substitutions[MAX_SUBSTITUTIONS];
static int g_numSubstitutions = 0;
static BOOL g_substitutionsLoaded = FALSE;

static TransformationEntry g_transformations[MAX_TRANSFORMATIONS];
static int g_numTransformations = 0;
static BOOL g_transformationsLoaded = FALSE;

/* Mirror mode: when enabled, SetPan values are negated (L↔R) */
static BOOL g_mirrorEnabled = FALSE;

static void LoadSubstitutions(void) {
    if (g_substitutionsLoaded) return;
    g_substitutionsLoaded = TRUE;
    
    /* Build path to substitution files (same directory as exe) */
    char exe[MAX_PATH] = {0};
    DWORD n = GetModuleFileNameA(NULL, exe, MAX_PATH);
    if (!n || n >= MAX_PATH) return;
    char *s = strrchr(exe, '\\');
    if (!s) s = strrchr(exe, '/');
    if (!s) return;
    *(s + 1) = '\0';
    
    /* Load each substitution file */
    DWORD sizes[] = {9600, 105840, 211680};
    for (int i = 0; i < 3; i++) {
        char path[MAX_PATH];
        snprintf(path, sizeof(path), "%sswap_%u.bin", exe, sizes[i]);
        
        HANDLE file = CreateFileA(path, GENERIC_READ, FILE_SHARE_READ, NULL,
                                  OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
        if (file == INVALID_HANDLE_VALUE) continue;
        
        DWORD fileSize = GetFileSize(file, NULL);
        if (fileSize == 0 || fileSize != sizes[i]) {
            CloseHandle(file);
            continue;
        }
        
        BYTE* data = (BYTE*)HeapAlloc(GetProcessHeap(), 0, fileSize);
        if (!data) {
            CloseHandle(file);
            continue;
        }
        
        DWORD bytesRead = 0;
        if (!ReadFile(file, data, fileSize, &bytesRead, NULL) || bytesRead != fileSize) {
            HeapFree(GetProcessHeap(), 0, data);
            CloseHandle(file);
            continue;
        }
        
        CloseHandle(file);
        
        g_substitutions[g_numSubstitutions].bufferSize = sizes[i];
        g_substitutions[g_numSubstitutions].data = data;
        g_substitutions[g_numSubstitutions].dataSize = fileSize;
        g_numSubstitutions++;
        
        Log("=== Loaded substitution for buffer size %u bytes ===\n", sizes[i]);
    }
    
    if (g_numSubstitutions > 0) {
        Log("=== Audio substitution ENABLED (%d patterns loaded) ===\n", g_numSubstitutions);
    } else {
        Log("=== Audio substitution DISABLED (no swap files found) ===\n");
    }
}

static void LoadTransformations(void) {
    if (g_transformationsLoaded) return;
    g_transformationsLoaded = TRUE;
    
    /* Build path to transform config file (same directory as exe) */
    char exe[MAX_PATH] = {0};
    DWORD n = GetModuleFileNameA(NULL, exe, MAX_PATH);
    if (!n || n >= MAX_PATH) return;
    char *s = strrchr(exe, '\\');
    if (!s) s = strrchr(exe, '/');
    if (!s) return;
    *(s + 1) = '\0';
    
    /* Load transform_mode.txt */
    char configPath[MAX_PATH];
    snprintf(configPath, sizeof(configPath), "%stransform_mode.txt", exe);
    
    HANDLE file = CreateFileA(configPath, GENERIC_READ, FILE_SHARE_READ, NULL,
                              OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
    if (file == INVALID_HANDLE_VALUE) {
        Log("=== Transform mode DISABLED (no config file) ===\n");
        return;
    }
    
    char buffer[4096];
    DWORD bytesRead = 0;
    if (!ReadFile(file, buffer, sizeof(buffer) - 1, &bytesRead, NULL) || bytesRead == 0) {
        CloseHandle(file);
        return;
    }
    CloseHandle(file);
    
    buffer[bytesRead] = '\0';
    
    /* Parse config: each line is "buffer_size:mode" (e.g., "211680:swap_stereo") */
    char *line = strtok(buffer, "\n\r");
    while (line && g_numTransformations < MAX_TRANSFORMATIONS) {
        DWORD bufferSize = 0;
        char modeStr[64] = {0};
        
        if (sscanf(line, "%u:%63s", &bufferSize, modeStr) == 2) {
            TransformMode mode = TRANSFORM_NONE;
            if (strcmp(modeStr, "swap_stereo") == 0) {
                mode = TRANSFORM_SWAP_STEREO;
            } else if (strcmp(modeStr, "invert") == 0) {
                mode = TRANSFORM_INVERT;
            } else if (strcmp(modeStr, "unreliable") == 0) {
                mode = TRANSFORM_UNRELIABLE;
            }
            
            if (mode != TRANSFORM_NONE && (bufferSize == 9600 || bufferSize == 105840 || bufferSize == 211680)) {
                g_transformations[g_numTransformations].bufferSize = bufferSize;
                g_transformations[g_numTransformations].mode = mode;
                g_numTransformations++;
                Log("=== Loaded transformation: buffer=%u mode=%s ===\n", bufferSize, modeStr);
                if (mode == TRANSFORM_SWAP_STEREO) {
                    g_mirrorEnabled = TRUE;
                }
            }
        }
        line = strtok(NULL, "\n\r");
    }
    
    if (g_numTransformations > 0) {
        Log("=== Transform mode ENABLED (%d transformations loaded) ===\n", g_numTransformations);
        if (g_mirrorEnabled) {
            Log("=== Mirror mode ENABLED (SetPan inversion active) ===\n");
        }
    } else {
        Log("=== Transform mode DISABLED (no valid transformations) ===\n");
    }
}

static TransformMode FindTransformation(DWORD bufferSize) {
    for (int i = 0; i < g_numTransformations; i++) {
        if (g_transformations[i].bufferSize == bufferSize) {
            return g_transformations[i].mode;
        }
    }
    return TRANSFORM_NONE;
}

static void ApplyStereoSwap(BYTE* buffer, DWORD size, WORD channels, WORD bits) {
    /* Swap left and right channels in 16-bit stereo PCM */
    /* Format: L0, R0, L1, R1, L2, R2, ... (each sample is 2 bytes) */
    /* Safe skip for mono or non-16-bit buffers */
    if (channels != 2 || bits != 16) return;
    if (size < 4) return;  /* Need at least 2 samples */
    
    DWORD numSamples = size / 4;  /* 4 bytes per stereo frame (2 bytes * 2 channels) */
    short* samples = (short*)buffer;
    
    for (DWORD i = 0; i < numSamples; i++) {
        short temp = samples[i * 2];      /* Left channel */
        samples[i * 2] = samples[i * 2 + 1];     /* Swap: R -> L */
        samples[i * 2 + 1] = temp;       /* Swap: L -> R */
    }
}

static void ApplyInversion(BYTE* buffer, DWORD size, WORD bits) {
    /* Invert audio signal (flip polarity) */
    /* Safe skip for non-16-bit buffers */
    if (bits != 16) return;
    short* samples = (short*)buffer;
    DWORD numSamples = size / 2;
    
    for (DWORD i = 0; i < numSamples; i++) {
        samples[i] = (short)(-samples[i]);
    }
}

static const BYTE* FindSubstitution(DWORD bufferSize) {
    for (int i = 0; i < g_numSubstitutions; i++) {
        if (g_substitutions[i].bufferSize == bufferSize) {
            return g_substitutions[i].data;
        }
    }
    return NULL;
}

/* ---------------------------------------------------------------------------
 * Real dsound
 * --------------------------------------------------------------------------- */

static HMODULE g_dsound = NULL;
static BOOL g_triedLoad = FALSE;
typedef HRESULT (WINAPI *LPDIRECTSOUNDCREATE)(const GUID* pcGuidDevice,
                                              LPDIRECTSOUND *ppDS,
                                              LPUNKNOWN pUnkOuter);

static LPDIRECTSOUNDCREATE g_realCreate = NULL;

static void LoadReal(void) {
    if (g_triedLoad) return;
    g_triedLoad = TRUE;
    char sys[MAX_PATH] = {0};
    UINT n = GetSystemDirectoryA(sys, MAX_PATH);
    char path[MAX_PATH] = {0};
    if (n && n < MAX_PATH) {
        snprintf(path, sizeof(path), "%s\\dsound.dll", sys);
    } else {
        strncpy(path, "dsound.dll", sizeof(path));
    }
    g_dsound = LoadLibraryA(path);
    if (g_dsound) {
        g_realCreate = (LPDIRECTSOUNDCREATE)GetProcAddress(g_dsound, "DirectSoundCreate");
        Log("=== dsound proxy: loaded real %s (%s) ===\n", path,
            g_realCreate ? "DirectSoundCreate OK" : "DirectSoundCreate MISSING");
    } else {
        Log("=== dsound proxy: FAILED to load real %s ===\n", path);
    }
}

/* ---------------------------------------------------------------------------
 * GUID helpers
 * --------------------------------------------------------------------------- */

static int GuidEq(const GUID* a, const GUID* b) {
    return memcmp(a, b, sizeof(GUID)) == 0;
}

/* IID_IUnknown is always available from Windows headers */
/* IID_IDirectSound and IID_IDirectSoundBuffer come from dsound.h */

/* ---------------------------------------------------------------------------
 * Forward declarations
 * --------------------------------------------------------------------------- */

typedef struct MyBufVtbl MyBufVtbl;
typedef struct MyBuf MyBuf;
typedef struct MyDS MyDS;
typedef struct MyDSVtbl MyDSVtbl;

/* ---------------------------------------------------------------------------
 * Unreliable composite mode (MVP)
 *
 * One fixed effect chain applied to every configured buffer:
 *   gain -> pitch -> echo, plus playback rate via effective frequency.
 * Values are hardcoded on purpose (the profile carries no parameters in the
 * MVP); tune them here and rebuild the proxy.
 * --------------------------------------------------------------------------- */

#define UNRELIABLE_GAIN            0.85
#define UNRELIABLE_RATE            0.94   /* playback-rate factor (frequency) */
#define UNRELIABLE_RATE_HEAVY      0.90   /* extra drag for the 105840 buffer (jumpscares/footsteps) */
#define UNRELIABLE_PITCH_SEMITONES (-1.0)
#define UNRELIABLE_ECHO_DELAY_MS   90.0
#define UNRELIABLE_ECHO_DECAY      0.30
#define UNRELIABLE_HIST_MARGIN     1024   /* extra pitch-history frames */

typedef struct {
    DWORD frameBytes;      /* bytes per PCM frame (1, 2 or 4) */
    DWORD rate;           /* sample rate captured at init */
    double pitchStep;     /* input frames consumed per output frame */
    /* Streaming state (frames since the last sound boundary) */
    DWORD inCount;        /* input frames stored in inHist */
    DWORD outCount;       /* output frames stored in outHist */
    double pitchPos;      /* absolute input position of the next output frame */
    BYTE* inHist;         /* ring with the most recent input frames (post-gain) */
    DWORD inHistFrames;
    BYTE* outHist;        /* ring with the last echoDelayFrames frames (post-pitch) */
    DWORD echoDelayFrames;
    /* Click-free resync of the pitch read position on long streams */
    DWORD xfadeFrames;    /* crossfade length in frames (~10 ms) */
    DWORD resyncRemaining;/* frames left in the active crossfade (0 = none) */
    double resyncFrom;    /* lagged read position during the crossfade */
    double resyncTo;      /* near-live read position during the crossfade */
    BOOL resyncLogged;    /* log only the first resync per buffer */
    /* Effective frequency handling */
    DWORD requestedFreq;  /* frequency the game asked for (0 = format rate) */
    BOOL freqApplied;     /* scaled frequency already pushed to the real buffer */
} UnreliableState;

static double UnreliableRateFor(DWORD totalBytes) {
    /* 105840 carries footsteps, doors and jumpscares: those sounds get the
       strongest drag. All other buffers use the default factor. */
    if (totalBytes == 105840) return UNRELIABLE_RATE_HEAVY;
    return UNRELIABLE_RATE;
}

static DWORD UnreliableScaleFreq(DWORD base, DWORD totalBytes) {
    if (base == 0) return 0;
    DWORD scaled = (DWORD)((double)base * UnreliableRateFor(totalBytes) + 0.5);
    if (scaled == 0) scaled = base;
    if (scaled < DSBFREQUENCY_MIN) scaled = DSBFREQUENCY_MIN;
    if (scaled > DSBFREQUENCY_MAX) scaled = DSBFREQUENCY_MAX;
    return scaled;
}

static void ResetUnreliableState(UnreliableState* st) {
    if (!st) return;
    st->inCount = 0;
    st->outCount = 0;
    st->pitchPos = 0.0;
    st->resyncRemaining = 0;
    st->resyncFrom = 0.0;
    st->resyncTo = 0.0;
    if (st->inHist) {
        ZeroMemory(st->inHist, (size_t)st->inHistFrames * st->frameBytes);
    }
    if (st->outHist) {
        ZeroMemory(st->outHist, (size_t)st->echoDelayFrames * st->frameBytes);
    }
}

static void UnreliableGetFrame(const BYTE* p, WORD channels, WORD bits, double* out) {
    if (bits == 16) {
        const short* s = (const short*)p;
        out[0] = (double)s[0];
        out[1] = (channels == 2) ? (double)s[1] : 0.0;
    } else {
        /* DirectSound 8-bit PCM is unsigned, centred at 128. */
        out[0] = (double)p[0] - 128.0;
        out[1] = (channels == 2) ? ((double)p[1] - 128.0) : 0.0;
    }
}

static short UnreliableClamp16(double v) {
    if (v <= -32768.0) return -32768;
    if (v >= 32767.0) return 32767;
    return (short)(v + (v >= 0.0 ? 0.5 : -0.5));
}

static BYTE UnreliableClamp8(double v) {
    if (v <= 0.0) return 0;
    if (v >= 255.0) return 255;
    return (BYTE)(v + 0.5);
}

static void UnreliablePutFrame(BYTE* p, WORD channels, WORD bits, const double* in) {
    if (bits == 16) {
        short* s = (short*)p;
        s[0] = UnreliableClamp16(in[0]);
        if (channels == 2) s[1] = UnreliableClamp16(in[1]);
    } else {
        p[0] = UnreliableClamp8(in[0] + 128.0);
        if (channels == 2) p[1] = UnreliableClamp8(in[1] + 128.0);
    }
}

/* ---------------------------------------------------------------------------
 * Wrapped IDirectSound
 * --------------------------------------------------------------------------- */

struct MyDSVtbl {
    HRESULT (CALLBACK *QueryInterface)(MyDS* self, REFIID riid, void** ppv);
    ULONG   (CALLBACK *AddRef)(MyDS* self);
    ULONG   (CALLBACK *Release)(MyDS* self);
    HRESULT (CALLBACK *CreateSoundBuffer)(MyDS* self, LPCDSBUFFERDESC desc,
                                          LPDIRECTSOUNDBUFFER* ppBuf, LPUNKNOWN outer);
    HRESULT (CALLBACK *GetCaps)(MyDS* self, LPDSCAPS caps);
    HRESULT (CALLBACK *DuplicateSoundBuffer)(MyDS* self, LPDIRECTSOUNDBUFFER original,
                                             LPDIRECTSOUNDBUFFER* duplicate);
    HRESULT (CALLBACK *SetCooperativeLevel)(MyDS* self, HWND hwnd, DWORD level);
    HRESULT (CALLBACK *Compact)(MyDS* self);
    HRESULT (CALLBACK *GetSpeakerConfig)(MyDS* self, LPDWORD config);
    HRESULT (CALLBACK *SetSpeakerConfig)(MyDS* self, DWORD config);
    HRESULT (CALLBACK *Initialize)(MyDS* self, LPCGUID guid);
};

struct MyDS {
    MyDSVtbl* vtbl;
    LPDIRECTSOUND real;
};

/* ---------------------------------------------------------------------------
 * Wrapped IDirectSoundBuffer
 * --------------------------------------------------------------------------- */

struct MyBufVtbl {
    HRESULT (CALLBACK *QueryInterface)(MyBuf* self, REFIID riid, void** ppv);
    ULONG   (CALLBACK *AddRef)(MyBuf* self);
    ULONG   (CALLBACK *Release)(MyBuf* self);
    HRESULT (CALLBACK *GetCaps)(MyBuf* self, LPDSBCAPS caps);
    HRESULT (CALLBACK *GetCurrentPosition)(MyBuf* self, LPDWORD play, LPDWORD write);
    HRESULT (CALLBACK *GetFormat)(MyBuf* self, LPWAVEFORMATEX fmt, DWORD alloc, LPDWORD written);
    HRESULT (CALLBACK *GetVolume)(MyBuf* self, LPLONG vol);
    HRESULT (CALLBACK *GetPan)(MyBuf* self, LPLONG pan);
    HRESULT (CALLBACK *GetFrequency)(MyBuf* self, LPDWORD freq);
    HRESULT (CALLBACK *GetStatus)(MyBuf* self, LPDWORD status);
    HRESULT (CALLBACK *Initialize)(MyBuf* self, LPDIRECTSOUND ds, LPCDSBUFFERDESC desc);
    HRESULT (CALLBACK *Lock)(MyBuf* self, DWORD offset, DWORD bytes,
                             LPVOID* p1, LPDWORD b1, LPVOID* p2, LPDWORD b2, DWORD flags);
    HRESULT (CALLBACK *Play)(MyBuf* self, DWORD r1, DWORD r2, DWORD flags);
    HRESULT (CALLBACK *SetCurrentPosition)(MyBuf* self, DWORD pos);
    HRESULT (CALLBACK *SetFormat)(MyBuf* self, LPCWAVEFORMATEX fmt);
    HRESULT (CALLBACK *SetVolume)(MyBuf* self, LONG vol);
    HRESULT (CALLBACK *SetPan)(MyBuf* self, LONG pan);
    HRESULT (CALLBACK *SetFrequency)(MyBuf* self, DWORD freq);
    HRESULT (CALLBACK *Stop)(MyBuf* self);
    HRESULT (CALLBACK *Unlock)(MyBuf* self, LPVOID p1, DWORD b1, LPVOID p2, DWORD b2);
    HRESULT (CALLBACK *Restore)(MyBuf* self);
};

struct MyBuf {
    MyBufVtbl* vtbl;
    LPDIRECTSOUNDBUFFER real;
    DWORD totalBytes;
    WORD channels, bits;
    DWORD rate;
    BOOL firstLockDone;
    DWORD lockCount;
    LPVOID lastP1;
    DWORD lastB1;
    LPVOID lastP2;
    DWORD lastB2;
    DWORD lastOffset;
    /* Fingerprinting: store first 1024 bytes of each unique sound */
    BYTE fingerprint[1024];
    DWORD fingerprintSize;
    /* Track last captured hash to detect new sounds */
    DWORD lastCapturedHash;
    /* Unreliable composite mode state (lazy; NULL when not applicable) */
    UnreliableState* unreliable;
    BOOL unreliableSkipLogged;
};

/* ---------------------------------------------------------------------------
 * Unreliable composite processing (needs the complete MyBuf)
 * --------------------------------------------------------------------------- */

static void FreeUnreliableState(MyBuf* self) {
    UnreliableState* st = self->unreliable;
    if (!st) return;
    if (st->inHist) HeapFree(GetProcessHeap(), 0, st->inHist);
    if (st->outHist) HeapFree(GetProcessHeap(), 0, st->outHist);
    HeapFree(GetProcessHeap(), 0, st);
    self->unreliable = NULL;
}

static UnreliableState* EnsureUnreliableState(MyBuf* self) {
    if (self->unreliable) return self->unreliable;
    WORD channels = self->channels;
    WORD bits = self->bits;
    DWORD rate = self->rate;
    if ((channels != 1 && channels != 2) || (bits != 8 && bits != 16) || rate == 0) {
        return NULL;
    }
    DWORD frameBytes = (DWORD)channels * (bits / 8);
    DWORD totalFrames = frameBytes ? self->totalBytes / frameBytes : 0;
    DWORD echoDelayFrames = (DWORD)((double)rate * UNRELIABLE_ECHO_DELAY_MS / 1000.0 + 0.5);
    if (echoDelayFrames < 1) echoDelayFrames = 1;
    /* Pitch reads lag (1 - step) * frames behind the input stream; keep a full
       buffer pass plus margin so ordinary sounds never need to resync. */
    DWORD inHistFrames = totalFrames + UNRELIABLE_HIST_MARGIN;

    BYTE* inHist = (BYTE*)HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY,
                                     (size_t)inHistFrames * frameBytes);
    BYTE* outHist = (BYTE*)HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY,
                                      (size_t)echoDelayFrames * frameBytes);
    UnreliableState* st = (inHist && outHist)
        ? (UnreliableState*)HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY, sizeof(UnreliableState))
        : NULL;
    if (!st) {
        if (inHist) HeapFree(GetProcessHeap(), 0, inHist);
        if (outHist) HeapFree(GetProcessHeap(), 0, outHist);
        return NULL;
    }
    st->frameBytes = frameBytes;
    st->rate = rate;
    st->pitchStep = pow(2.0, UNRELIABLE_PITCH_SEMITONES / 12.0);
    st->inHist = inHist;
    st->inHistFrames = inHistFrames;
    st->outHist = outHist;
    st->echoDelayFrames = echoDelayFrames;
    st->xfadeFrames = (DWORD)((double)rate * 0.010 + 0.5);
    if (st->xfadeFrames < 16) st->xfadeFrames = 16;
    self->unreliable = st;
    Log("  Unreliable init buf=%p totalBytes=%u ch=%u bits=%u rate=%u frameBytes=%u echoFrames=%u inHistFrames=%u xfade=%u pitchStep=%.5f\n",
        (void*)self, self->totalBytes, channels, bits, rate,
        frameBytes, echoDelayFrames, inHistFrames, st->xfadeFrames, st->pitchStep);
    return st;
}

static void ApplyUnreliableFrequency(MyBuf* self) {
    UnreliableState* st = self->unreliable;
    if (!st || st->freqApplied) return;
    DWORD base = st->requestedFreq ? st->requestedFreq : self->rate;
    if (!base) return;
    DWORD scaled = UnreliableScaleFreq(base, self->totalBytes);
    st->freqApplied = TRUE;  /* never retry on every chunk */
    HRESULT hr = self->real->lpVtbl->SetFrequency(self->real, scaled);
    if (SUCCEEDED(hr)) {
        Log("  Unreliable freq buf=%p totalBytes=%u %u -> %u (x%.2f)\n",
            (void*)self, self->totalBytes, base, scaled, UnreliableRateFor(self->totalBytes));
    } else {
        Log("  Unreliable freq buf=%p FAILED hr=0x%08X (PCM effects continue)\n",
            (void*)self, (unsigned)hr);
    }
}

/* Reads one pitched frame from inHist at the given fractional position. */
static void UnreliableReadAt(const UnreliableState* st, WORD channels, WORD bits,
                             double pos, double* out) {
    DWORD i0 = (DWORD)pos;
    double frac = pos - (double)i0;
    double va[2] = {0.0, 0.0};
    UnreliableGetFrame(st->inHist + (size_t)(i0 % st->inHistFrames) * st->frameBytes,
                       channels, bits, va);
    if (frac > 0.0) {
        double vb[2] = {0.0, 0.0};
        UnreliableGetFrame(st->inHist + (size_t)((i0 + 1) % st->inHistFrames) * st->frameBytes,
                           channels, bits, vb);
        double w = 1.0 - frac;
        out[0] = va[0] * w + vb[0] * frac;
        out[1] = (channels == 2) ? (va[1] * w + vb[1] * frac) : 0.0;
    } else {
        out[0] = va[0];
        out[1] = va[1];
    }
}

static void ApplyUnreliableChunk(MyBuf* self, UnreliableState* st, BYTE* p, DWORD bytes) {
    WORD channels = self->channels;
    WORD bits = self->bits;
    DWORD frameBytes = st->frameBytes;
    if (!p || bytes < frameBytes) return;
    DWORD frames = bytes / frameBytes;  /* trailing partial frames are left untouched */

    for (DWORD i = 0; i < frames; i++) {
        BYTE* frame = p + (size_t)i * frameBytes;
        double dry[2] = {0.0, 0.0};
        UnreliableGetFrame(frame, channels, bits, dry);

        /* 1) gain (saturates only when written back) */
        dry[0] *= UNRELIABLE_GAIN;
        if (channels == 2) dry[1] *= UNRELIABLE_GAIN;

        /* 2) store the gained frame so pitch reads can lag behind the stream */
        BYTE* inSlot = st->inHist + (size_t)(st->inCount % st->inHistFrames) * frameBytes;
        UnreliablePutFrame(inSlot, channels, bits, dry);

        /* 3) pitch: interpolate the input stream at the fractional read
           position. On long streams without a sound boundary the lagged read
           eventually reaches the end of the input ring; it is then crossfaded
           back to a near-live position so the resync stays click-free. */
        double pd[2] = {0.0, 0.0};
        if (st->resyncRemaining == 0) {
            double pos = st->pitchPos;
            DWORD lag = st->inCount - (DWORD)pos;  /* pos never passes inCount */
            if (lag + st->xfadeFrames + 8 >= st->inHistFrames && st->inCount >= 2) {
                if (!st->resyncLogged) {
                    st->resyncLogged = TRUE;
                    Log("  Unreliable resync buf=%p totalBytes=%u (long stream, crossfade %u frames)\n",
                        (void*)self, self->totalBytes, st->xfadeFrames);
                }
                st->resyncFrom = pos;
                st->resyncTo = (double)(st->inCount - 2);
                st->resyncRemaining = st->xfadeFrames;
            } else {
                UnreliableReadAt(st, channels, bits, pos, pd);
                st->pitchPos = pos + st->pitchStep;
            }
        }
        if (st->resyncRemaining > 0) {
            double w = 1.0 - (double)st->resyncRemaining / (double)st->xfadeFrames;
            double a[2] = {0.0, 0.0};
            double b[2] = {0.0, 0.0};
            UnreliableReadAt(st, channels, bits, st->resyncFrom, a);
            UnreliableReadAt(st, channels, bits, st->resyncTo, b);
            pd[0] = a[0] * (1.0 - w) + b[0] * w;
            pd[1] = (channels == 2) ? (a[1] * (1.0 - w) + b[1] * w) : 0.0;
            st->resyncFrom += st->pitchStep;
            st->resyncTo += st->pitchStep;
            st->resyncRemaining--;
            st->pitchPos = st->resyncTo;
        }

        /* 4) echo: mix one delayed, attenuated copy of the pitched output */
        BYTE* outSlot = st->outHist + (size_t)(st->outCount % st->echoDelayFrames) * frameBytes;
        double delayed[2] = {0.0, 0.0};
        if (st->outCount >= st->echoDelayFrames) {
            /* This slot still holds the frame written echoDelayFrames ago. */
            UnreliableGetFrame(outSlot, channels, bits, delayed);
        }
        UnreliablePutFrame(outSlot, channels, bits, pd);

        /* 5) final mix with format-correct saturation */
        double out[2];
        out[0] = pd[0] + UNRELIABLE_ECHO_DECAY * delayed[0];
        out[1] = pd[1] + UNRELIABLE_ECHO_DECAY * delayed[1];
        UnreliablePutFrame(frame, channels, bits, out);

        st->inCount++;
        st->outCount++;
    }
}

/* ---------------------------------------------------------------------------
 * MyDS implementations
 * --------------------------------------------------------------------------- */

static HRESULT CALLBACK MyDS_QueryInterface(MyDS* self, REFIID riid, void** ppv) {
    if (!ppv) return E_POINTER;
    if (GuidEq(riid, &IID_IUnknown) || GuidEq(riid, &IID_IDirectSound)) {
        *ppv = self;
        self->real->lpVtbl->AddRef(self->real);
        return S_OK;
    }
    return self->real->lpVtbl->QueryInterface(self->real, riid, ppv);
}

static ULONG CALLBACK MyDS_AddRef(MyDS* self) {
    return self->real->lpVtbl->AddRef(self->real);
}

static ULONG CALLBACK MyDS_Release(MyDS* self) {
    ULONG r = self->real->lpVtbl->Release(self->real);
    return r;
}

/* Forward declare InitBufVtbl before use */
static void InitBufVtbl(MyBufVtbl* v);

static HRESULT CALLBACK MyDS_CreateSoundBuffer(MyDS* self, LPCDSBUFFERDESC desc,
                                               LPDIRECTSOUNDBUFFER* ppBuf, LPUNKNOWN outer) {
    HRESULT hr = self->real->lpVtbl->CreateSoundBuffer(self->real, desc, ppBuf, outer);
    if (desc) {
        const WAVEFORMATEX* w = desc->lpwfxFormat;
        Log("CreateSoundBuffer flags=0x%08X bytes=%u fmt=%s\n",
            desc->dwFlags, desc->dwBufferBytes, w ? "yes" : "(NULL)");
        if (w) {
            Log("  fmt: tag=%u ch=%u rate=%u avg=%u align=%u bits=%u extra=%u\n",
                w->wFormatTag, w->nChannels, w->nSamplesPerSec,
                w->nAvgBytesPerSec, w->nBlockAlign, w->wBitsPerSample, w->cbSize);
        }
    } else {
        Log("CreateSoundBuffer desc=NULL\n");
    }
    if (SUCCEEDED(hr) && *ppBuf) {
        MyBuf* b = (MyBuf*)HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY, sizeof(MyBuf));
        MyBufVtbl* vtbl = (MyBufVtbl*)HeapAlloc(GetProcessHeap(), 0, sizeof(MyBufVtbl));
        if (b && vtbl) {
            InitBufVtbl(vtbl);
            b->vtbl = vtbl;
            b->real = *ppBuf;
            b->firstLockDone = FALSE;
            b->lockCount = 0;
            b->fingerprintSize = 0;
            b->lastCapturedHash = 0;  /* Initialize to 0, no sound captured yet */
            if (desc) {
                b->totalBytes = desc->dwBufferBytes;
                if (desc->lpwfxFormat) {
                    b->channels = desc->lpwfxFormat->nChannels;
                    b->bits = desc->lpwfxFormat->wBitsPerSample;
                    b->rate = desc->lpwfxFormat->nSamplesPerSec;
                } else { b->channels = 0; b->bits = 0; b->rate = 0; }
            } else { b->totalBytes = 0; b->channels = 0; b->bits = 0; b->rate = 0; }
            Log("  -> buffer wrapped %p (real %p)\n", (void*)b, (void*)(*ppBuf));
            *ppBuf = (LPDIRECTSOUNDBUFFER)b;
        }
    }
    return hr;
}

static HRESULT CALLBACK MyDS_GetCaps(MyDS* self, LPDSCAPS caps) {
    return self->real->lpVtbl->GetCaps(self->real, caps);
}
static HRESULT CALLBACK MyDS_DuplicateSoundBuffer(MyDS* self, LPDIRECTSOUNDBUFFER original,
                                                  LPDIRECTSOUNDBUFFER* duplicate) {
    return self->real->lpVtbl->DuplicateSoundBuffer(self->real, original, duplicate);
}
static HRESULT CALLBACK MyDS_SetCooperativeLevel(MyDS* self, HWND hwnd, DWORD level) {
    Log("SetCooperativeLevel hwnd=0x%p level=%u\n", (void*)hwnd, level);
    return self->real->lpVtbl->SetCooperativeLevel(self->real, hwnd, level);
}
static HRESULT CALLBACK MyDS_Compact(MyDS* self) {
    return self->real->lpVtbl->Compact(self->real);
}
static HRESULT CALLBACK MyDS_GetSpeakerConfig(MyDS* self, LPDWORD config) {
    return self->real->lpVtbl->GetSpeakerConfig(self->real, config);
}
static HRESULT CALLBACK MyDS_SetSpeakerConfig(MyDS* self, DWORD config) {
    return self->real->lpVtbl->SetSpeakerConfig(self->real, config);
}
static HRESULT CALLBACK MyDS_Initialize(MyDS* self, LPCGUID guid) {
    return self->real->lpVtbl->Initialize(self->real, guid);
}

/* ---------------------------------------------------------------------------
 * MyBuf implementations
 * --------------------------------------------------------------------------- */

static HRESULT CALLBACK MyBuf_QueryInterface(MyBuf* self, REFIID riid, void** ppv) {
    if (!ppv) return E_POINTER;
    if (GuidEq(riid, &IID_IUnknown) || GuidEq(riid, &IID_IDirectSoundBuffer)) {
        *ppv = self;
        self->real->lpVtbl->AddRef(self->real);
        return S_OK;
    }
    return self->real->lpVtbl->QueryInterface(self->real, riid, ppv);
}
static ULONG CALLBACK MyBuf_AddRef(MyBuf* self) {
    return self->real->lpVtbl->AddRef(self->real);
}
static ULONG CALLBACK MyBuf_Release(MyBuf* self) {
    return self->real->lpVtbl->Release(self->real);
}
static HRESULT CALLBACK MyBuf_GetCaps(MyBuf* self, LPDSBCAPS caps) {
    return self->real->lpVtbl->GetCaps(self->real, caps);
}
static HRESULT CALLBACK MyBuf_GetCurrentPosition(MyBuf* self, LPDWORD play, LPDWORD write) {
    return self->real->lpVtbl->GetCurrentPosition(self->real, play, write);
}
static HRESULT CALLBACK MyBuf_GetFormat(MyBuf* self, LPWAVEFORMATEX fmt, DWORD alloc, LPDWORD written) {
    return self->real->lpVtbl->GetFormat(self->real, fmt, alloc, written);
}
static HRESULT CALLBACK MyBuf_GetVolume(MyBuf* self, LPLONG vol) {
    return self->real->lpVtbl->GetVolume(self->real, vol);
}
static HRESULT CALLBACK MyBuf_GetPan(MyBuf* self, LPLONG pan) {
    return self->real->lpVtbl->GetPan(self->real, pan);
}
static HRESULT CALLBACK MyBuf_GetFrequency(MyBuf* self, LPDWORD freq) {
    /* Report the frequency the game asked for, not the scaled one. */
    if (self->unreliable && self->unreliable->requestedFreq) {
        if (freq) *freq = self->unreliable->requestedFreq;
        return DS_OK;
    }
    return self->real->lpVtbl->GetFrequency(self->real, freq);
}
static HRESULT CALLBACK MyBuf_GetStatus(MyBuf* self, LPDWORD status) {
    return self->real->lpVtbl->GetStatus(self->real, status);
}
static HRESULT CALLBACK MyBuf_Initialize(MyBuf* self, LPDIRECTSOUND ds, LPCDSBUFFERDESC desc) {
    return self->real->lpVtbl->Initialize(self->real, ds, desc);
}
static HRESULT CALLBACK MyBuf_Lock(MyBuf* self, DWORD offset, DWORD bytes,
                                   LPVOID* p1, LPDWORD b1, LPVOID* p2, LPDWORD b2, DWORD flags) {
    /* Store Lock parameters for substitution in Unlock */
    HRESULT hr = self->real->lpVtbl->Lock(self->real, offset, bytes, p1, b1, p2, b2, flags);
    if (SUCCEEDED(hr)) {
        self->lastP1 = *p1;
        self->lastB1 = *b1;
        self->lastP2 = *p2;
        self->lastB2 = *b2;
        self->lastOffset = offset;
        self->lockCount++;
        if (self->lockCount % 100 == 1) {
            Log("  Lock #%u buf=%p totalBytes=%u offset=%u bytes=%u\n",
                self->lockCount, (void*)self, self->totalBytes, offset, bytes);
        }
    }
    return hr;
}
static HRESULT CALLBACK MyBuf_Play(MyBuf* self, DWORD r1, DWORD r2, DWORD flags) {
    if (self->unreliable) {
        /* A new sound is starting: clear echo/pitch continuity state. */
        ResetUnreliableState(self->unreliable);
    }
    Log("  Play buf=%p totalBytes=%u flags=0x%X\n", (void*)self, self->totalBytes, flags);
    return self->real->lpVtbl->Play(self->real, r1, r2, flags);
}
static HRESULT CALLBACK MyBuf_SetCurrentPosition(MyBuf* self, DWORD pos) {
    if (self->unreliable) {
        /* Rewinding marks a new sound: clear echo/pitch continuity state. */
        ResetUnreliableState(self->unreliable);
    }
    return self->real->lpVtbl->SetCurrentPosition(self->real, pos);
}
static HRESULT CALLBACK MyBuf_SetFormat(MyBuf* self, LPCWAVEFORMATEX fmt) {
    if (fmt) {
        self->channels = fmt->nChannels;
        self->bits = fmt->wBitsPerSample;
        self->rate = fmt->nSamplesPerSec;
        if (self->unreliable) {
            /* Format changed: rebuild the effect state for the new format. */
            FreeUnreliableState(self);
        }
        Log("  SetFormat buf=%p tag=%u ch=%u rate=%u align=%u bits=%u\n",
            (void*)self, fmt->wFormatTag, fmt->nChannels, fmt->nSamplesPerSec,
            fmt->nBlockAlign, fmt->wBitsPerSample);
    }
    return self->real->lpVtbl->SetFormat(self->real, fmt);
}
static HRESULT CALLBACK MyBuf_SetVolume(MyBuf* self, LONG vol) {
    return self->real->lpVtbl->SetVolume(self->real, vol);
}
static HRESULT CALLBACK MyBuf_SetPan(MyBuf* self, LONG pan) {
    LONG effective = g_mirrorEnabled ? -pan : pan;
    if (g_mirrorEnabled && pan != 0) {
        Log("  SetPan[MIRROR] buf=%p totalBytes=%u pan=%ld -> %ld\n",
            (void*)self, self->totalBytes, pan, effective);
    }
    return self->real->lpVtbl->SetPan(self->real, effective);
}
static HRESULT CALLBACK MyBuf_SetFrequency(MyBuf* self, DWORD freq) {
    if (FindTransformation(self->totalBytes) == TRANSFORM_UNRELIABLE) {
        UnreliableState* st = EnsureUnreliableState(self);
        if (st) {
            /* Remember what the game asked for and scale it once; repeated
               calls must not compound the rate factor. */
            DWORD base = (freq == DSBFREQUENCY_ORIGINAL && self->rate) ? self->rate : freq;
            st->requestedFreq = base;
            return self->real->lpVtbl->SetFrequency(
                self->real, UnreliableScaleFreq(base, self->totalBytes));
        }
    }
    return self->real->lpVtbl->SetFrequency(self->real, freq);
}
static HRESULT CALLBACK MyBuf_Stop(MyBuf* self) {
    Log("  Stop buf=%p\n", (void*)self);
    return self->real->lpVtbl->Stop(self->real);
}
static HRESULT CALLBACK MyBuf_Unlock(MyBuf* self, LPVOID p1, DWORD b1, LPVOID p2, DWORD b2) {
#if FINGERPRINT_CAPTURE_ENABLED
    /* CAPTURE FINGERPRINT: capture only at buffer start (offset=0) to avoid streaming chunks */
    if (p1 && b1 > 0 && self->lastOffset == 0) {
        /* Capture up to 1024 bytes as fingerprint */
        DWORD fpSize = (b1 < 1024) ? b1 : 1024;
        
        /* Compute hash for this sound */
        DWORD hash = 0;
        for (DWORD i = 0; i < fpSize; i++) {
            hash = hash * 31 + ((BYTE*)p1)[i];
        }
        
        /* Only capture if this is a NEW sound (different hash from last) */
        if (hash != self->lastCapturedHash) {
            memcpy(self->fingerprint, p1, fpSize);
            self->fingerprintSize = fpSize;
            self->lastCapturedHash = hash;
            
            /* Log fingerprint details */
            Log("=== NEW SOUND EVENT ===\n");
            Log("  Buffer: %p (size=%u bytes)\n", (void*)self, self->totalBytes);
            Log("  Hash: 0x%08X\n", hash);
            Log("  First %u bytes captured as fingerprint\n", fpSize);
            Log("  Timestamp: %lu ms since game start\n", GetTickCount());
            
            /* Save fingerprint to file for offline comparison */
            char exe[MAX_PATH] = {0};
            GetModuleFileNameA(NULL, exe, MAX_PATH);
            char *s = strrchr(exe, '\\');
            if (s) {
                *(s + 1) = '\0';
                char fpPath[MAX_PATH];
                snprintf(fpPath, sizeof(fpPath), "%sfingerprint_%u_0x%08X.bin", 
                         exe, self->totalBytes, hash);
                HANDLE f = CreateFileA(fpPath, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, 
                                       FILE_ATTRIBUTE_NORMAL, NULL);
                if (f != INVALID_HANDLE_VALUE) {
                    DWORD w = 0;
                    WriteFile(f, p1, b1, &w, NULL);
                    CloseHandle(f);
                    Log("  Saved full audio to: %s\n", fpPath);
                }
            }
            Log("=====================\n");
        }
    }
#endif /* FINGERPRINT_CAPTURE_ENABLED */

    /* SUBSTITUTION: overwrite with swap data if available */
    const BYTE* substitution = FindSubstitution(self->totalBytes);
    if (substitution && self->totalBytes > 0 && p1 && b1 > 0) {
        DWORD toCopy = b1;
        DWORD offset = self->lastOffset;
        DWORD subOffset = offset % self->totalBytes;
        
        DWORD copied = 0;
        while (copied < toCopy) {
            DWORD chunk = (toCopy - copied < self->totalBytes - subOffset) 
                          ? (toCopy - copied) 
                          : (self->totalBytes - subOffset);
            memcpy((BYTE*)p1 + copied, substitution + subOffset, chunk);
            copied += chunk;
            subOffset = (subOffset + chunk) % self->totalBytes;
        }
        
        if (p2 && b2 > 0) {
            subOffset = (offset + b1) % self->totalBytes;
            copied = 0;
            while (copied < b2) {
                DWORD chunk = (b2 - copied < self->totalBytes - subOffset)
                              ? (b2 - copied)
                              : (self->totalBytes - subOffset);
                memcpy((BYTE*)p2 + copied, substitution + subOffset, chunk);
                copied += chunk;
                subOffset = (subOffset + chunk) % self->totalBytes;
            }
        }
    }
    
    /* TRANSFORMATION: apply runtime transformations if configured */
    /* Applied after substitution so mirror mode works on replaced audio too */
    TransformMode transform = FindTransformation(self->totalBytes);
    if (transform != TRANSFORM_NONE && self->totalBytes > 0 && p1 && b1 > 0) {
        switch (transform) {
            case TRANSFORM_SWAP_STEREO:
                if (self->channels == 2 && self->bits == 16) {
                    ApplyStereoSwap((BYTE*)p1, b1, self->channels, self->bits);
                    if (p2 && b2 > 0) {
                        ApplyStereoSwap((BYTE*)p2, b2, self->channels, self->bits);
                    }
                }
                break;
            case TRANSFORM_INVERT:
                ApplyInversion((BYTE*)p1, b1, self->bits);
                if (p2 && b2 > 0) {
                    ApplyInversion((BYTE*)p2, b2, self->bits);
                }
                break;
            case TRANSFORM_UNRELIABLE: {
                UnreliableState* st = EnsureUnreliableState(self);
                if (st) {
                    ApplyUnreliableFrequency(self);
                    ApplyUnreliableChunk(self, st, (BYTE*)p1, b1);
                    if (p2 && b2 > 0) {
                        ApplyUnreliableChunk(self, st, (BYTE*)p2, b2);
                    }
                } else if (!self->unreliableSkipLogged) {
                    self->unreliableSkipLogged = TRUE;
                    Log("  Unreliable skip buf=%p totalBytes=%u: unsupported format (ch=%u bits=%u rate=%u)\n",
                        (void*)self, self->totalBytes, self->channels, self->bits, self->rate);
                }
                break;
            }
            default:
                break;
        }
    }
    
    return self->real->lpVtbl->Unlock(self->real, p1, b1, p2, b2);
}
static HRESULT CALLBACK MyBuf_Restore(MyBuf* self) {
    return self->real->lpVtbl->Restore(self->real);
}

/* ---------------------------------------------------------------------------
 * Vtable initializers
 * --------------------------------------------------------------------------- */

static void InitBufVtbl(MyBufVtbl* v) {
    v->QueryInterface = MyBuf_QueryInterface;
    v->AddRef = MyBuf_AddRef;
    v->Release = MyBuf_Release;
    v->GetCaps = MyBuf_GetCaps;
    v->GetCurrentPosition = MyBuf_GetCurrentPosition;
    v->GetFormat = MyBuf_GetFormat;
    v->GetVolume = MyBuf_GetVolume;
    v->GetPan = MyBuf_GetPan;
    v->GetFrequency = MyBuf_GetFrequency;
    v->GetStatus = MyBuf_GetStatus;
    v->Initialize = MyBuf_Initialize;
    v->Lock = MyBuf_Lock;
    v->Play = MyBuf_Play;
    v->SetCurrentPosition = MyBuf_SetCurrentPosition;
    v->SetFormat = MyBuf_SetFormat;
    v->SetVolume = MyBuf_SetVolume;
    v->SetPan = MyBuf_SetPan;
    v->SetFrequency = MyBuf_SetFrequency;
    v->Stop = MyBuf_Stop;
    v->Unlock = MyBuf_Unlock;
    v->Restore = MyBuf_Restore;
}

static void InitDSVtbl(MyDSVtbl* v) {
    v->QueryInterface = MyDS_QueryInterface;
    v->AddRef = MyDS_AddRef;
    v->Release = MyDS_Release;
    v->CreateSoundBuffer = MyDS_CreateSoundBuffer;
    v->GetCaps = MyDS_GetCaps;
    v->DuplicateSoundBuffer = MyDS_DuplicateSoundBuffer;
    v->SetCooperativeLevel = MyDS_SetCooperativeLevel;
    v->Compact = MyDS_Compact;
    v->GetSpeakerConfig = MyDS_GetSpeakerConfig;
    v->SetSpeakerConfig = MyDS_SetSpeakerConfig;
    v->Initialize = MyDS_Initialize;
}

/* ---------------------------------------------------------------------------
 * Exported DirectSoundCreate (ordinal 1)
 * --------------------------------------------------------------------------- */

HRESULT WINAPI DirectSoundCreate(const GUID* pcGuidDevice,
                                 LPDIRECTSOUND* ppDS,
                                 LPUNKNOWN pUnkOuter) {
    LoadReal();
    LoadSubstitutions();  /* Load audio substitution files */
    LoadTransformations();  /* Load runtime transformations */
    Log("DirectSoundCreate(guid=%s ppDS=%p outer=%p)\n",
        pcGuidDevice ? "custom" : "NULL(default)", (void*)ppDS, (void*)pUnkOuter);
    if (!g_realCreate) return DSERR_NODRIVER;
    if (!ppDS) return DSERR_INVALIDPARAM;

    LPDIRECTSOUND real = NULL;
    HRESULT hr = g_realCreate(pcGuidDevice, &real, pUnkOuter);
    if (FAILED(hr)) {
        Log("  -> real DirectSoundCreate failed hr=0x%08X\n", (unsigned)hr);
        return hr;
    }

    MyDS* w = (MyDS*)HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY, sizeof(MyDS));
    MyDSVtbl* vtbl = (MyDSVtbl*)HeapAlloc(GetProcessHeap(), 0, sizeof(MyDSVtbl));
    if (!w || !vtbl) {
        real->lpVtbl->Release(real);
        return DSERR_OUTOFMEMORY;
    }
    InitDSVtbl(vtbl);
    w->vtbl = vtbl;
    w->real = real;

    *ppDS = (LPDIRECTSOUND)w;
    Log("  -> real DSound created (%p), returning wrapper %p\n", (void*)real, (void*)w);
    return hr;
}

/* Extra exports for completeness */
HRESULT WINAPI DirectSoundCreate8(const GUID* pcGuidDevice,
                                  LPDIRECTSOUND8* ppDS,
                                  LPUNKNOWN pUnkOuter) {
    LoadReal();
    Log("DirectSoundCreate8 called\n");
    typedef HRESULT (WINAPI* Fn8)(const GUID*, LPDIRECTSOUND8*, LPUNKNOWN);
    Fn8 fn = NULL;
    if (g_dsound) fn = (Fn8)GetProcAddress(g_dsound, "DirectSoundCreate8");
    if (!fn) return DSERR_NODRIVER;
    return fn(pcGuidDevice, ppDS, pUnkOuter);
}

HRESULT WINAPI DirectSoundEnumerateA(LPDSENUMCALLBACKA callback, LPVOID ctx) {
    LoadReal();
    typedef HRESULT (WINAPI* Fn)(LPDSENUMCALLBACKA, LPVOID);
    Fn fn = NULL;
    if (g_dsound) fn = (Fn)GetProcAddress(g_dsound, "DirectSoundEnumerateA");
    return fn ? fn(callback, ctx) : DSERR_NODRIVER;
}

HRESULT WINAPI DirectSoundEnumerateW(LPDSENUMCALLBACKW callback, LPVOID ctx) {
    LoadReal();
    typedef HRESULT (WINAPI* Fn)(LPDSENUMCALLBACKW, LPVOID);
    Fn fn = NULL;
    if (g_dsound) fn = (Fn)GetProcAddress(g_dsound, "DirectSoundEnumerateW");
    return fn ? fn(callback, ctx) : DSERR_NODRIVER;
}
