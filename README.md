# Violão Flash — Aprenda Violão de Verdade com Microfone

Um jogo leve em **Python** (Pygame-CE + NumPy + SoundDevice) estilo **Guitar Flash / Rocksmith** que escuta o seu **violão acústico ou guitarra** em tempo real pelo microfone do PC e ensina desde as cordas soltas até riffs, melodias e acordes completos.

## Recursos

- **Reconhecimento Real pelo Microfone (DSP em tempo real)**:
  - **Notas isoladas**: Algoritmo **YIN** acelerado via FFT (alta precisão em todas as 6 cordas, de `E2 = 82.4 Hz` até notas agudas).
  - **Acordes completos**: **Chromagrama (Pitch Class Profile)** treinado para a física das cordas abertas do violão (`Em`, `Am`, `C`, `G`, `D`, `E`, `A`, `Dm`, `F`, `Bm`).
- **2 Modos de Prática**:
  - **Modo Treino (Espera Acertar)**: a pista pausa automaticamente na nota/acorde até você tocar certo no seu violão.
  - **Modo Arcade (Guitar Flash)**: ritmo contínuo com pontuação, combo, multiplicador (`x1` a `x4`), precisão e estrelas.
- **Trilha Progressiva com 7 Lições Embutidas**:
  1. Cordas Soltas (`E A D G B e`)
  2. Escala de Dó Maior (1ª posição)
  3. Riff Clássico de Rock (`0-3-5-6`)
  4. Ode à Alegria (Beethoven)
  5. Primeiros Acordes (`Em`, `Am`, `C`)
  6. Progressão Pop (`G - D - Em - C`)
  7. Roda de Violão (`A, D, E, Dm, C, G, Am`)
- **Afinador Cromático de 6 Cordas** com som de referência sintetizado (Karplus-Strong).
- **Laboratório Interativo de Acordes** com diagrama de dedos, som de exemplo e gráfico de espectro ao vivo.
- **Configurações de Áudio**: escolha o microfone, ajuste ganho, filtro de ruído (Noise Gate) e ative o **Modo Simulação Teclado** (`1-6` / `ESPAÇO`) para testar mesmo sem violão na mão.

## Como Rodar

Dê dois cliques em `run.bat` ou execute no terminal:

```powershell
.\.venv\Scripts\python.exe main.py
```

## Atalhos Durante a Lição

- `H` — Ouvir o som de referência da nota/acorde atual
- `W` — Alternar Modo Treino (Espera) / Modo Arcade
- `M` — Ligar/Desligar Metrônomo
- `R` — Reiniciar lição
- `ESPAÇO` / `ESC` — Pausar (no Modo Simulação Teclado, `1-6` ou `ESPAÇO` simula o toque)

## Criar, importar e compartilhar (novo)

O jogo tem duas extensões próprias. Ambas são arquivos ZIP com um `manifest.json` dentro:

| Extensão    | O que é                         | Conteúdo                                         |
|-------------|----------------------------------|--------------------------------------------------|
| `.vfchart`  | uma música/fase                  | `manifest.json`, `chart.json`                    |
| `.vfskin`   | uma aparência (skin)             | `manifest.json`, `skin.json`, PNGs opcionais     |

**Importar**: arraste o arquivo para a janela do jogo, use o botão *Importar* do menu, coloque em `data/import/`
ou passe como argumento (`run.bat minha.vfchart`; dá para associar a extensão ao `run.bat` no Windows).
**Exportar**: botão *Exportar esta música* no menu / *Exportar* no editor / *Exportar .vfskin* na tela de Skins.
Arquivos importados são validados (nomes, tamanhos, notas, cores, PNGs) e nunca sobrescrevem as lições embutidas.

### Criador de Fases (menu → *+ Criar fase*)
Clique nas faixas das 6 cordas para pôr notas (casa 0-12) e na faixa de acordes para pôr acordes; arraste para mover,
botão direito apaga, `Espaço` toca a pré-escuta com a bateria da música, *Testar no jogo* abre a fase de verdade e volta ao editor.
Marque seções (INTRO / VERSO / REFRÃO) na faixa amarela: a bateria muda de energia conforme o nome. `F1` mostra todos os atalhos.
Fases salvas aparecem na aba **Comunidade**. Para editar uma música embutida use *Duplicar e editar*.

### Skins (menu → *Skins*)
*Nova skin* copia a skin atual para `data/skins/<nome>/`. Edite as cores na própria tela (as gemas acompanham as cores das cordas)
ou troque qualquer PNG de `assets/sprites/` colocando um arquivo de **mesmo nome** na pasta da skin (`fretboard_neck.png`, `gem_red.png`...).

## Bateria adaptativa
O acompanhamento é montado a partir do chart de cada música (`audio/drum_arranger.py`): energia por compasso (nomes de seção ou repetição de frases),
bumbo nas trocas de acorde, viradas a cada 4/8 compassos, rufo antes do refrão, pausas abrem espaço e o último compasso fecha com prato.
No editor, *Bateria: Auto / Clássica / Off* escolhe o modo; *Ritmo* escolhe o gênero base.

## Dicas de captação do microfone
Use fone de ouvido se puder (a bateria sai pelo alto-falante). Sem fone, o jogo mede o vazamento na contagem inicial e compensa sozinho.
Se o microfone travar, o jogo reabre sozinho; o estado aparece em `engine.input_health`.

## Músicas Customizadas

Músicas importadas do Cifra Club e fases criadas no editor ficam em `data/songs/*.json` (formato em `guitar_learn/music/chart_io.py`).
