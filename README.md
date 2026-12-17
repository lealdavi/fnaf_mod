# FNAF Mod

![Python](https://img.shields.io/badge/Python-3.12-blue)
![Plataforma](https://img.shields.io/badge/plataforma-Windows-blueviolet)
![Licença](https://img.shields.io/badge/licen%C3%A7a-MIT-green)

## Conceito

O **FNAF Mod** é uma ferramenta de linha de comando para criar, aplicar,
verificar e **reverter** modificações de áudio em uma cópia local do
*Five Nights at Freddy's 4*, jogo de 32 bits construído em Clickteam Fusion.

O projeto **não distribui o jogo, executáveis, WAVs originais ou assets
comerciais**: o usuário aponta para uma instalação que já possui. Todas as
alterações são reversíveis — cada `apply` cria um backup completo com hashes
SHA-256 antes de escrever qualquer arquivo, e `restore` devolve a instalação
exatamente ao estado original.

As modificações agem por dois caminhos:

- **Runtime (`swap`)**: a ferramenta gera arquivos de configuração
  (`transform_mode.txt` e `swap_*.bin`) e um **proxy `dsound.dll` de 32 bits**
  intercepta o áudio do DirectSound enquanto o jogo roda. Os WAVs permanecem
  intactos — o efeito é aplicado em tempo real, por buffer de som.
- **Offline (`file`)**: transformações aplicadas diretamente em WAVs
  específicos, com backup prévio. Usado por perfis personalizados via
  `--profile`.

A abordagem vale para qualquer jogo Clickteam que reproduza áudio via
DirectSound; FNAF 4 é o caso de uso concreto.

## Pré-requisitos e recursos

- **Python 3.12+** e o gerenciador [uv](https://docs.astral.sh/uv/) para a CLI;
- **Windows 10/11** com uma cópia local do FNAF 4 (executável de 32 bits);
- Para os perfis runtime, um compilador C de 32 bits para construir o proxy:
  MinGW-w64 (`i686-w64-mingw32-gcc`) ou `gcc -m32`. O script
  `audio_hook\build_dsound.bat` detecta automaticamente o MSYS2 MinGW32 em
  `C:\msys64\mingw32`;
- Bibliotecas Python: Typer, Pydantic e pytest (gerenciadas pelo `uv`).

## Estrutura do Projeto

```
fnaf_mod/
├── src/fnaf_mod/
│   ├── cli/app.py                  # CLI (Typer): profiles, status, apply, restore, verify
│   ├── apply.py                    # Contrato de transformações + backup/rollback
│   ├── transformations.py          # Registro dos perfis embutidos
│   ├── profiles/models.py          # Modelo Pydantic dos perfis offline
│   ├── swap_profiles.py            # Modelo Pydantic dos perfis runtime
│   ├── swap_transformation.py      # Gera transform_mode.txt / swap_*.bin
│   ├── swap_generator.py           # Conversão WAV -> swap_*.bin
│   ├── transform_config.py         # Criação/remoção de transform_mode.txt
│   ├── audio/                      # Transformações offline de WAV
│   ├── backup/                     # Backup com SHA-256 e restauração transacional
│   ├── integrity/                  # Verificação contra o manifesto
│   ├── game_detector/              # Detecção e validação da instalação
│   └── logger/                     # Logs em texto ou JSON Lines
├── audio_hook/
│   ├── dsound_proxy.c              # Proxy DirectSound (perfis runtime)
│   ├── dsound_proxy.def
│   ├── build_dsound.bat            # Compila o dsound.dll de 32 bits
│   ├── winmm_proxy.cpp (+ build.bat)   # Proxy legado opcional
│   └── README.md
├── profiles/                       # mirror-mode, meme-nightmare, unreliable-hearing
├── assets/meme/zegotinha.wav       # Áudio usado pelo meme-nightmare
├── scripts/                        # Utilitários (geração de assets, análise de WAVs)
├── tests/                          # Pytest (CLI, perfis, engine, backup, DSP offline)
├── arquitetura.md                  # Documentação de arquitetura
├── PROFILES_GUIDE.md               # Guia completo de perfis
└── visao_do_projeto.md             # Visão do projeto
```

A documentação operacional detalhada (troubleshooting, build passo a passo e
limitações completas) está preservada em
[docs/README-detalhado.md](docs/README-detalhado.md).

## Como Funciona

### Comandos da CLI

| Comando | O que faz |
|---|---|
| `uv run fnaf-mod profiles` | Lista os perfis embutidos (texto ou `--json`) |
| `uv run fnaf-mod status -r <jogo>` | Mostra a instalação e o estado do backup |
| `uv run fnaf-mod apply -t <perfil> -r <jogo> -y` | Cria o backup e aplica o perfil |
| `uv run fnaf-mod apply ... --dry-run` | Mostra o plano sem escrever nada |
| `uv run fnaf-mod verify -r <jogo>` | Compara os arquivos atuais com os hashes esperados |
| `uv run fnaf-mod restore -r <jogo> -y` | Restaura o original e remove artefatos runtime |

### Perfis

Perfis são arquivos JSON declarativos, validados por Pydantic. Perfis
**runtime** declaram operações por `buffer_size`; perfis **offline** declaram
operações por `target` (caminho de WAV). Operações do mesmo alvo são
encadeadas na ordem em que aparecem.

### Backup e integridade

1. `apply` varre a instalação inteira, copia cada arquivo e calcula o
   SHA-256 de todos (`manifest.json`);
2. Os arquivos planejados são escritos de forma atômica;
3. `expected.json` registra os hashes do resultado;
4. `verify` compara a instalação atual com o manifesto;
5. `restore` valida **todos** os hashes antes de copiar (backup corrompido
   nunca altera a instalação), restaura via diretório de staging e remove
   `transform_mode.txt` e `swap_*.bin`;
6. Se qualquer escrita falhar no meio do caminho, o rollback é automático.

### O proxy `dsound.dll` (runtime)

O jogo carrega o proxy colocado ao lado do executável. O proxy encaminha tudo
para o `dsound.dll` real do sistema e intercepta:

| Chamada interceptada | Uso |
|---|---|
| `DirectSoundCreate` / `CreateSoundBuffer` | Envolve os objetos e registra tamanho, canais, bits e taxa de cada buffer |
| `Lock` / `Unlock` | Guarda as regiões escritas pelo jogo e aplica a substituição/transformação configurada antes de liberar o buffer real |
| `SetPan` | `mirror-mode`: panorama invertido (`pan` → `-pan`) |
| `SetFrequency` / `GetFrequency` | `unreliable`: escala a frequência efetiva e devolve ao jogo o valor que ele pediu |
| `Play` / `SetCurrentPosition` | `unreliable`: reinicia o estado de eco/pitch (novo som) |

A configuração é lida **uma única vez** na inicialização do jogo: trocar de
perfil exige fechar o jogo, aplicar e reabrir.

### O modo composto `unreliable`

Uma única cadeia fixa de efeitos aplicada a todos os buffers suportados
(PCM 8-bit unsigned mono e PCM 16-bit mono/estéreo), com estado contínuo por
buffer para manter a continuidade do streaming:

| Efeito | Valor | Implementação |
|---|---|---|
| Ganho | `0.85` | Multiplica a amplitude com saturação correta por formato |
| Taxa de reprodução | `0.94` (`0.90` no buffer 105840) | Frequência efetiva do DirectSound; o buffer dos jumpscares arrasta mais |
| Pitch | `-1.0` semitom | Reamostragem com interpolação linear e histórico de entrada por buffer; ressincronização com crossfade (~10 ms) em streams longos |
| Eco | `90 ms`, decay `0.30` | Uma cópia atrasada via anel de saída por buffer |

Resultado percebido: sons ~**1.9 semitons** mais graves e ~6% mais longos; no
buffer dos jumpscares, ~**2.8 semitons** mais graves e ~11% mais longos, com
eco de "corredor vazio".

## Perfis embutidos

| Perfil | Tipo | Efeito |
|---|---|---|
| `mirror-mode` (v4) | runtime | Espelha a imagem estéreo inteira: troca L/R no PCM e inverte o `SetPan` |
| `meme-nightmare` (v2) | runtime | Substitui todos os sons do buffer 211680 (respiração, risadas, ambiência) por `zegotinha.wav` |
| `unreliable-hearing` (v2) | runtime | Cadeia composta de ganho, pitch, eco e arraste de velocidade em todos os sons suportados |

| Buffer | Formato observado | Sons |
|---|---|---|
| `9600` | PCM 8-bit unsigned mono, 8000 Hz | Cliques e sons muito curtos |
| `105840` | PCM 16-bit, 22050 Hz | Passos, portas, jumpscares, Foxy |
| `211680` | PCM 16-bit estéreo, 44100 Hz | Respiração, risadas, ambiência, sons longos |

## Fluxo de Execução

### 1. Aplicação de um perfil (CLI)

```
apply -t <perfil> -r <jogo>
  ↓
Detector valida a instalação
  ↓
Perfil carregado e validado (Pydantic)
  ↓
Plano de escrita gerado (transform_mode.txt / swap_*.bin / WAVs)
  ↓
Backup completo com hashes SHA-256 (manifest.json)
  ↓
Escrita atômica dos arquivos planejados
  ↓
expected.json registra o resultado
  ↓
Log da operação (texto ou JSONL)
```

### 2. Runtime durante o jogo

```
Jogo inicia e carrega o dsound.dll (proxy) ao lado do .exe
  ↓
Proxy carrega o dsound.dll real do System32 (SysWOW64)
  ↓
 Lê transform_mode.txt e swap_*.bin uma única vez
  ↓
Jogo escreve áudio: Lock() → preenche o PCM → Unlock()
  ↓
Unlock() do proxy:
  - substitui o conteúdo com swap_*.bin (se houver)
  - aplica a transformação do buffer (swap_stereo / invert / unreliable)
  ↓
Unlock() real do DirectSound
```

### 3. Modo `unreliable`, por pedaço de áudio

```
Chunk de PCM chega no Unlock() (p1 e, se der wraparound, p2)
  ↓
Ganho (0.85) e armazenamento no anel de entrada
  ↓
Pitch: leitura na posição fracionária (passo 0.9439 por frame)
       ├─ histórico contínuo entre chunks do mesmo som
       └─ ressincronização com crossfade em streams longos
  ↓
Eco: saída = som atual + 0.30 × (amostra de 90 ms atrás)
  ↓
Saturação (8-bit: 0..255 centrado em 128 | 16-bit: -32768..32767)
```

## Exemplo de execução

```powershell
cd C:\...\fnaf_mod
$game = "C:\...\fnaf-mod-test"

uv run fnaf-mod profiles                          # perfis disponíveis
uv run fnaf-mod restore -r $game -y               # estado original
uv run fnaf-mod apply -t unreliable-hearing -r $game -y
uv run fnaf-mod verify -r $game                   # integridade OK
& "$game\FiveNightsatFreddys4.exe"                # ouvir o efeito

# trocar de perfil exige fechar o jogo antes:
uv run fnaf-mod apply -t mirror-mode -r $game -y
& "$game\FiveNightsatFreddys4.exe"

uv run fnaf-mod restore -r $game -y               # volta ao original
```

Trecho real do log do proxy (`dsound_proxy.log`) com o perfil
`unreliable-hearing` ativo:

```
=== Loaded transformation: buffer=9600 mode=unreliable ===
=== Loaded transformation: buffer=105840 mode=unreliable ===
=== Loaded transformation: buffer=211680 mode=unreliable ===
=== Transform mode ENABLED (3 transformations loaded) ===
  Unreliable init buf=0x... ch=2 bits=16 rate=44100 frameBytes=4 echoFrames=3969 xfade=441 pitchStep=0.94387
  Unreliable freq buf=0x... 44100 -> 41454 (x0.94)
```

## Instalação

1. Instale o **Python 3.12+** e o **uv** (`pip install uv` ou
   `winget install astral-sh.uv`);
2. Obtenha o projeto (clone ou copie a pasta) e, na raiz, deixe o `uv`
   resolver as dependências:
   ```powershell
   uv run fnaf-mod version
   ```
3. Compile o proxy de 32 bits e copie para a pasta do jogo:
   ```powershell
   cd audio_hook
   .\build_dsound.bat
   cd ..
   Copy-Item audio_hook\dsound.dll "<pasta-do-jogo>\" -Force
   ```
4. Feche o jogo, aplique um perfil e abra o jogo para ouvir.

## Transformações suportadas

**Runtime (via `transform_mode.txt` / `swap_*.bin`):**

| Modo | Efeito |
|---|---|
| `swap_stereo` | Troca os canais L/R (PCM 16-bit estéreo) |
| `invert` | Inverte a polaridade do sinal (PCM 16-bit) |
| `unreliable` | Cadeia composta descrita acima (8-bit mono e 16-bit mono/estéreo) |
| `replace` | Substitui o buffer pelo conteúdo de `swap_<size>.bin` |

**Offline (perfis `file`, via `--profile`):**

`swap_stereo_channels`, `gain`, `pitch_shift`, `time_stretch`, `echo`,
`normalize`, `replace`.

## Limitações e Considerações

1. **Seleção apenas por tamanho de buffer**: todos os sons de um buffer
   recebem a mesma transformação; não há isolamento por som individual;
2. **Sem hot reload**: a configuração é lida na inicialização; trocar de
   perfil exige reiniciar o jogo;
3. **Eco limitado ao buffer**: a cauda do eco não se estende além do fim dos
   dados de cada som;
4. **Taxa e pitch acoplados**: a velocidade via frequência altera também o
   tom (o pitch adicional do modo `unreliable` é um efeito separado);
5. **Reamostragem linear**: o pitch pode apresentar artefatos audíveis em
   valores extremos; os valores atuais foram validados no jogo;
6. **Só 32 bits**: funciona com o executável de 32 bits do jogo (que é o
   caso do FNAF 4);
7. **Perfis offline precisam dos WAVs soltos**: o jogo embute os assets no
   executável; transformações `file` exigem os WAVs em `sounds/` na instalação.

## Bugs conhecidos

- `apply`/`restore` exigem o jogo **fechado** (arquivos em uso);
- `restore` devolve a `dsound.dll` que estava no backup: se você recompilou
  o proxy, recopie a DLL para a pasta do jogo **depois** de `restore`/`apply`;
- a captura de "fingerprints" do proxy está desativada por padrão
  (`FINGERPRINT_CAPTURE_ENABLED` em `dsound_proxy.c`); arquivos
  `fingerprint_*.bin` antigos na pasta do jogo são lixo de diagnóstico e podem
  ser apagados;
- dois testes assumem ambiente Linux (separadores de caminho e `chmod`) e
  falham no Windows: `test_cli.py::test_verify_reports_extra_files_only_with_flag`
  e `test_fs.py::test_atomic_write_preserves_existing_mode`. Os demais 145
  testes passam.

## Autores

- Davi Siqueira
- Rafaela Eduarda Pereira do Nascimento
