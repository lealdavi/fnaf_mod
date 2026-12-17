/*
 * Teste: silenciar TODOS os buffers de áudio do FNAF4
 * Se o som ambiente parar = estamos no buffer certo
 * Se continuar = som vem de outro caminho
 */

#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#define CINTERFACE
#include <dsound.h>

#include <stdio.h>

static HANDLE g_log = INVALID_HANDLE_VALUE;

static void Log(const char* fmt, ...) {
    if (g_log == INVALID_HANDLE_VALUE) {
        char exe[MAX_PATH] = {0};
        GetModuleFileNameA(NULL, exe, MAX_PATH);
        char *s = strrchr(exe, '\\');
        if (s) { *(s+1) = '\0'; strcat(s, "dsound_silence.log"); }
        else { strcpy(exe, "C:\\dsound_silence.log"); }
        g_log = CreateFileA(exe, FILE_APPEND_DATA, FILE_SHARE_READ, NULL,
                            OPEN_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    }
    if (g_log == INVALID_HANDLE_VALUE) return;
    char buf[512];
    va_list ap;
    va_start(ap, fmt);
    int len = vsnprintf(buf, sizeof(buf), fmt, ap);
    va_end(ap);
    if (len > 0) {
        DWORD w = 0;
        WriteFile(g_log, buf, len, &w, NULL);
    }
}

/* Real dsound */
static HMODULE g_dsound = NULL;
typedef HRESULT (WINAPI *FnCreate)(const GUID*, LPDIRECTSOUND*, LPUNKNOWN);
static FnCreate g_realCreate = NULL;

/* Wrapper structs */
typedef struct MyBuf MyBuf;
typedef struct MyBufVtbl MyBufVtbl;
typedef struct MyDS MyDS;
typedef struct MyDSVtbl MyDSVtbl;

struct MyDSVtbl {
    HRESULT (CALLBACK *QueryInterface)(MyDS*, REFIID, void**);
    ULONG   (CALLBACK *AddRef)(MyDS*);
    ULONG   (CALLBACK *Release)(MyDS*);
    HRESULT (CALLBACK *CreateSoundBuffer)(MyDS*, LPCDSBUFFERDESC, LPDIRECTSOUNDBUFFER*, LPUNKNOWN);
    HRESULT (CALLBACK *GetCaps)(MyDS*, LPDSCAPS);
    HRESULT (CALLBACK *DuplicateSoundBuffer)(MyDS*, LPDIRECTSOUNDBUFFER, LPDIRECTSOUNDBUFFER*);
    HRESULT (CALLBACK *SetCooperativeLevel)(MyDS*, HWND, DWORD);
    HRESULT (CALLBACK *Compact)(MyDS*);
    HRESULT (CALLBACK *GetSpeakerConfig)(MyDS*, LPDWORD);
    HRESULT (CALLBACK *SetSpeakerConfig)(MyDS*, DWORD);
    HRESULT (CALLBACK *Initialize)(MyDS*, LPCGUID);
};

struct MyDS {
    MyDSVtbl* vtbl;
    LPDIRECTSOUND real;
};

struct MyBufVtbl {
    HRESULT (CALLBACK *QueryInterface)(MyBuf*, REFIID, void**);
    ULONG   (CALLBACK *AddRef)(MyBuf*);
    ULONG   (CALLBACK *Release)(MyBuf*);
    HRESULT (CALLBACK *GetCaps)(MyBuf*, LPDSBCAPS);
    HRESULT (CALLBACK *GetCurrentPosition)(MyBuf*, LPDWORD, LPDWORD);
    HRESULT (CALLBACK *GetFormat)(MyBuf*, LPWAVEFORMATEX, DWORD, LPDWORD);
    HRESULT (CALLBACK *GetVolume)(MyBuf*, LPLONG);
    HRESULT (CALLBACK *GetPan)(MyBuf*, LPLONG);
    HRESULT (CALLBACK *GetFrequency)(MyBuf*, LPDWORD);
    HRESULT (CALLBACK *GetStatus)(MyBuf*, LPDWORD);
    HRESULT (CALLBACK *Initialize)(MyBuf*, LPDIRECTSOUND, LPCDSBUFFERDESC);
    HRESULT (CALLBACK *Lock)(MyBuf*, DWORD, DWORD, LPVOID*, LPDWORD, LPVOID*, LPDWORD, DWORD);
    HRESULT (CALLBACK *Play)(MyBuf*, DWORD, DWORD, DWORD);
    HRESULT (CALLBACK *SetCurrentPosition)(MyBuf*, DWORD);
    HRESULT (CALLBACK *SetFormat)(MyBuf*, LPCWAVEFORMATEX);
    HRESULT (CALLBACK *SetVolume)(MyBuf*, LONG);
    HRESULT (CALLBACK *SetPan)(MyBuf*, LONG);
    HRESULT (CALLBACK *SetFrequency)(MyBuf*, DWORD);
    HRESULT (CALLBACK *Stop)(MyBuf*);
    HRESULT (CALLBACK *Unlock)(MyBuf*, LPVOID, DWORD, LPVOID, DWORD);
    HRESULT (CALLBACK *Restore)(MyBuf*);
};

struct MyBuf {
    MyBufVtbl* vtbl;
    LPDIRECTSOUNDBUFFER real;
    DWORD totalBytes;
    DWORD lockCount;
};

static void InitBufVtbl(MyBufVtbl*);
static void InitDSVtbl(MyDSVtbl*);

/* SILENCIAR TUDO: escrever zeros em TODOS os Locks */
static HRESULT CALLBACK MyBuf_Lock(MyBuf* self, DWORD offset, DWORD bytes,
                                   LPVOID* p1, LPDWORD b1, LPVOID* p2, LPDWORD b2, DWORD flags) {
    HRESULT hr = self->real->lpVtbl->Lock(self->real, offset, bytes, p1, b1, p2, b2, flags);
    if (SUCCEEDED(hr) && *p1 && *b1 > 0) {
        /* ZERAR completamente o buffer locked */
        memset(*p1, 0, *b1);
        if (*p2 && *b2 > 0) {
            memset(*p2, 0, *b2);
        }
        self->lockCount++;
        if (self->lockCount % 100 == 1) {
            Log("  SILENCED buffer %p (lock #%u, offset=%u, bytes=%u)\n",
                (void*)self, self->lockCount, offset, bytes);
        }
    }
    return hr;
}

static HRESULT CALLBACK MyBuf_Play(MyBuf* self, DWORD r1, DWORD r2, DWORD flags) {
    Log("  PLAY buffer %p totalBytes=%u flags=0x%X\n", (void*)self, self->totalBytes, flags);
    return self->real->lpVtbl->Play(self->real, r1, r2, flags);
}

static HRESULT CALLBACK MyBuf_Stop(MyBuf* self) {
    Log("  STOP buffer %p\n", (void*)self);
    return self->real->lpVtbl->Stop(self->real);
}

/* Outros métodos: delegar para o real */
#define DELEGATE(method, args) return self->real->lpVtbl->method(self->real, args)

static HRESULT CALLBACK MyBuf_QueryInterface(MyBuf* self, REFIID riid, void** ppv) { DELEGATE(QueryInterface, (riid, ppv)); }
static ULONG CALLBACK MyBuf_AddRef(MyBuf* self) { DELEGATE(AddRef, ()); }
static ULONG CALLBACK MyBuf_Release(MyBuf* self) { DELEGATE(Release, ()); }
static HRESULT CALLBACK MyBuf_GetCaps(MyBuf* self, LPDSBCAPS caps) { DELEGATE(GetCaps, (caps)); }
static HRESULT CALLBACK MyBuf_GetCurrentPosition(MyBuf* self, LPDWORD p, LPDWORD w) { DELEGATE(GetCurrentPosition, (p, w)); }
static HRESULT CALLBACK MyBuf_GetFormat(MyBuf* self, LPWAVEFORMATEX f, DWORD a, LPDWORD w) { DELEGATE(GetFormat, (f, a, w)); }
static HRESULT CALLBACK MyBuf_GetVolume(MyBuf* self, LPLONG v) { DELEGATE(GetVolume, (v)); }
static HRESULT CALLBACK MyBuf_GetPan(MyBuf* self, LPLONG p) { DELEGATE(GetPan, (p)); }
static HRESULT CALLBACK MyBuf_GetFrequency(MyBuf* self, LPDWORD f) { DELEGATE(GetFrequency, (f)); }
static HRESULT CALLBACK MyBuf_GetStatus(MyBuf* self, LPDWORD s) { DELEGATE(GetStatus, (s)); }
static HRESULT CALLBACK MyBuf_Initialize(MyBuf* self, LPDIRECTSOUND d, LPCDSBUFFERDESC desc) { DELEGATE(Initialize, (d, desc)); }
static HRESULT CALLBACK MyBuf_SetCurrentPosition(MyBuf* self, DWORD p) { DELEGATE(SetCurrentPosition, (p)); }
static HRESULT CALLBACK MyBuf_SetFormat(MyBuf* self, LPCWAVEFORMATEX f) { DELEGATE(SetFormat, (f)); }
static HRESULT CALLBACK MyBuf_SetVolume(MyBuf* self, LONG v) { DELEGATE(SetVolume, (v)); }
static HRESULT CALLBACK MyBuf_SetPan(MyBuf* self, LONG p) { DELEGATE(SetPan, (p)); }
static HRESULT CALLBACK MyBuf_SetFrequency(MyBuf* self, DWORD f) { DELEGATE(SetFrequency, (f)); }
static HRESULT CALLBACK MyBuf_Unlock(MyBuf* self, LPVOID p1, DWORD b1, LPVOID p2, DWORD b2) { DELEGATE(Unlock, (p1, b1, p2, b2)); }
static HRESULT CALLBACK MyBuf_Restore(MyBuf* self) { DELEGATE(Restore, ()); }

static HRESULT CALLBACK MyDS_QueryInterface(MyDS* self, REFIID riid, void** ppv) { DELEGATE(QueryInterface, (riid, ppv)); }
static ULONG CALLBACK MyDS_AddRef(MyDS* self) { DELEGATE(AddRef, ()); }
static ULONG CALLBACK MyDS_Release(MyDS* self) { DELEGATE(Release, ()); }

static HRESULT CALLBACK MyDS_CreateSoundBuffer(MyDS* self, LPCDSBUFFERDESC desc,
                                               LPDIRECTSOUNDBUFFER* ppBuf, LPUNKNOWN outer) {
    HRESULT hr = self->real->lpVtbl->CreateSoundBuffer(self->real, desc, ppBuf, outer);
    if (desc) {
        Log("CreateSoundBuffer bytes=%u fmt=%s\n", desc->dwBufferBytes,
            desc->lpwfxFormat ? "yes" : "NULL");
    }
    if (SUCCEEDED(hr) && *ppBuf) {
        MyBuf* b = (MyBuf*)HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY, sizeof(MyBuf));
        MyBufVtbl* vtbl = (MyBufVtbl*)HeapAlloc(GetProcessHeap(), 0, sizeof(MyBufVtbl));
        if (b && vtbl) {
            InitBufVtbl(vtbl);
            b->vtbl = vtbl;
            b->real = *ppBuf;
            b->totalBytes = desc ? desc->dwBufferBytes : 0;
            b->lockCount = 0;
            *ppBuf = (LPDIRECTSOUNDBUFFER)b;
            Log("  -> wrapped buffer %p (real %p, size=%u)\n", (void*)b, (void*)(*ppBuf), b->totalBytes);
        }
    }
    return hr;
}

static HRESULT CALLBACK MyDS_GetCaps(MyDS* self, LPDSCAPS c) { DELEGATE(GetCaps, (c)); }
static HRESULT CALLBACK MyDS_DuplicateSoundBuffer(MyDS* self, LPDIRECTSOUNDBUFFER o, LPDIRECTSOUNDBUFFER* d) { DELEGATE(DuplicateSoundBuffer, (o, d)); }
static HRESULT CALLBACK MyDS_SetCooperativeLevel(MyDS* self, HWND h, DWORD l) {
    Log("SetCooperativeLevel hwnd=0x%p level=%u\n", (void*)h, l);
    DELEGATE(SetCooperativeLevel, (h, l));
}
static HRESULT CALLBACK MyDS_Compact(MyDS* self) { DELEGATE(Compact, ()); }
static HRESULT CALLBACK MyDS_GetSpeakerConfig(MyDS* self, LPDWORD c) { DELEGATE(GetSpeakerConfig, (c)); }
static HRESULT CALLBACK MyDS_SetSpeakerConfig(MyDS* self, DWORD c) { DELEGATE(SetSpeakerConfig, (c)); }
static HRESULT CALLBACK MyDS_Initialize(MyDS* self, LPCGUID g) { DELEGATE(Initialize, (g)); }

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

HRESULT WINAPI DirectSoundCreate(const GUID* g, LPDIRECTSOUND* ppDS, LPUNKNOWN u) {
    if (!g_dsound) {
        char sys[MAX_PATH] = {0};
        GetSystemDirectoryA(sys, MAX_PATH);
        char path[MAX_PATH];
        snprintf(path, sizeof(path), "%s\\dsound.dll", sys);
        g_dsound = LoadLibraryA(path);
        if (g_dsound) g_realCreate = (FnCreate)GetProcAddress(g_dsound, "DirectSoundCreate");
    }
    Log("=== SILENCE TEST: DirectSoundCreate ===\n");
    if (!g_realCreate || !ppDS) return DSERR_NODRIVER;
    
    LPDIRECTSOUND real = NULL;
    HRESULT hr = g_realCreate(g, &real, u);
    if (FAILED(hr)) return hr;
    
    MyDS* w = (MyDS*)HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY, sizeof(MyDS));
    MyDSVtbl* vtbl = (MyDSVtbl*)HeapAlloc(GetProcessHeap(), 0, sizeof(MyDSVtbl));
    InitDSVtbl(vtbl);
    w->vtbl = vtbl;
    w->real = real;
    *ppDS = (LPDIRECTSOUND)w;
    Log("  -> wrapped DSound %p (real %p)\n", (void*)w, (void*)real);
    return hr;
}

HRESULT WINAPI DirectSoundCreate8(const GUID* g, LPDIRECTSOUND8* ppDS, LPUNKNOWN u) {
    if (!g_dsound) DirectSoundCreate(g, NULL, NULL);
    typedef HRESULT (WINAPI* Fn8)(const GUID*, LPDIRECTSOUND8*, LPUNKNOWN);
    Fn8 fn = g_dsound ? (Fn8)GetProcAddress(g_dsound, "DirectSoundCreate8") : NULL;
    return fn ? fn(g, ppDS, u) : DSERR_NODRIVER;
}

HRESULT WINAPI DirectSoundEnumerateA(LPDSENUMCALLBACKA c, LPVOID x) {
    if (!g_dsound) DirectSoundCreate(NULL, NULL, NULL);
    typedef HRESULT (WINAPI* Fn)(LPDSENUMCALLBACKA, LPVOID);
    Fn fn = g_dsound ? (Fn)GetProcAddress(g_dsound, "DirectSoundEnumerateA") : NULL;
    return fn ? fn(c, x) : DSERR_NODRIVER;
}

HRESULT WINAPI DirectSoundEnumerateW(LPDSENUMCALLBACKW c, LPVOID x) {
    if (!g_dsound) DirectSoundCreate(NULL, NULL, NULL);
    typedef HRESULT (WINAPI* Fn)(LPDSENUMCALLBACKW, LPVOID);
    Fn fn = g_dsound ? (Fn)GetProcAddress(g_dsound, "DirectSoundEnumerateW") : NULL;
    return fn ? fn(c, x) : DSERR_NODRIVER;
}
