# The LIV window on Windows / A janela do LIV no Windows

## English

The LIV is software, so on Windows it opens in **its own window** —
not as a tab in your browser. Clicking the LIV icon starts the
reader on your machine (no black terminal, ever) and, once it
answers, opens a standalone window titled **"LIV — Biblioteca"**:
no address bar, no tabs, no favourites, its own entry on the taskbar.
An empty shelf stocks itself from inside that window: the
**"Colocar as obras iniciais na prateleira"** button puts the starter
works that come with the LIV on your shelf in one click. No terminal
is needed to use the LIV; the equivalent terminal commands live on
the reader's help page, in the operator section, for whoever runs a
shelf that way.

### How the window is made (and why)

The launcher (`cypherlibrary/winlauncher.py`) opens the window with
**Edge app mode**: it locates `msedge.exe` in the standard install
roots (`Program Files (x86)\Microsoft\Edge\Application\msedge.exe`,
then `Program Files\...`) and runs it as
`msedge.exe --app=<reader URL> --user-data-dir=<shelf>\liv-janela`.
The dedicated profile folder inside the shelf keeps the LIV window
separate from your everyday Edge profile — your history, extensions
and signed-in accounts never mix with it — and it is disposable
cache: deleting `liv-janela` loses only window state, never books.
The window takes its title and icon from the reader page itself; no
`--app-id` is passed, because that flag names an already-installed
web app and inventing one would claim an installation that never
happened. A second click on the LIV icon reuses the running reader
and opens a fresh app window onto it (Edge may instead focus the
window already open for that profile); no second server starts.

Only if Edge is absent or fails to start does the launcher fall back
to your default browser, and it records that fallback in `liv.log`
in the shelf folder, so "it opened in my browser" is diagnosable
after the fact. Every other failure keeps the existing guarantee: a
Portuguese message box plus `liv-erro.log`, never silence.

Alternatives considered and rejected:

- **WebView2** — a real embedded web view, but it means shipping or
  depending on an extra runtime, accepting its licensing terms, and
  maintaining a fragile native bridge from the bundled Python. More
  moving parts to break on a machine we cannot test on, for the same
  pixels Edge app mode already gives.
- **tkinter** — the Python embeddable distribution we bundle does
  not include it, and rebuilding the whole reader as a native-widget
  UI would fork the interface into two products to maintain.
- **A browser tab** (the previous behaviour) — rejected by the first
  real user: if it opens in the browser, there was no point
  installing software.

Honest limits: the window is rendered by Edge, so it is an app
window, not a native-widget program; if Edge is removed from the
machine, the fallback is the default browser (logged). The installer
remains unsigned, so SmartScreen may warn on first launch.

## Português

O LIV é um programa, então no Windows ele abre **na janela dele** —
não como uma aba do seu navegador. Clicar no ícone do LIV inicia o
leitor na sua máquina (sem janela preta de terminal, nunca) e, quando
ele responde, abre uma janela própria com o título
**"LIV — Biblioteca"**: sem barra de endereço, sem abas, sem
favoritos, com entrada própria na barra de tarefas. Uma prateleira
vazia se abastece de dentro dessa janela: o botão
**"Colocar as obras iniciais na prateleira"** coloca as obras
iniciais que já vêm com o LIV na sua prateleira com um clique. Não é
preciso terminal para usar o LIV; os comandos equivalentes ficam na
página de ajuda do leitor, na seção de quem opera, para quem mantém
uma prateleira desse jeito.

### Como a janela é feita (e por quê)

O lançador (`cypherlibrary/winlauncher.py`) abre a janela com o
**modo aplicativo do Edge**: ele localiza o `msedge.exe` nos caminhos
padrão de instalação
(`Program Files (x86)\Microsoft\Edge\Application\msedge.exe`, depois
`Program Files\...`) e o roda como
`msedge.exe --app=<endereço do leitor> --user-data-dir=<prateleira>\liv-janela`.
A pasta de perfil própria dentro da prateleira mantém a janela do LIV
separada do seu perfil de todo dia do Edge — seu histórico, suas
extensões e suas contas nunca se misturam com ela — e é cache
descartável: apagar `liv-janela` perde só o estado da janela, nunca
livros. A janela pega o título e o ícone da própria página do leitor;
nenhum `--app-id` é passado, porque essa opção nomeia um aplicativo
web já instalado e inventar um seria afirmar uma instalação que nunca
aconteceu. Um segundo clique no ícone do LIV reaproveita o leitor que
já está rodando e abre uma janela nova dele (o Edge pode, em vez
disso, focar a janela já aberta daquele perfil); nenhum segundo
servidor é iniciado.

Só se o Edge não existir ou não conseguir iniciar é que o lançador
recorre ao seu navegador padrão, e ele registra esse recurso no
`liv.log` da pasta da prateleira, para um "abriu no meu navegador"
ser diagnosticável depois. Qualquer outra falha mantém a garantia de
sempre: caixa de mensagem em português e `liv-erro.log`, nunca
silêncio.

Alternativas consideradas e recusadas:

- **WebView2** — uma visão web embutida de verdade, mas significa
  embutir ou depender de um runtime extra, aceitar os termos de
  licença dele e manter uma ponte nativa frágil a partir do Python
  embutido. Mais peças para quebrar numa máquina onde não podemos
  testar, pelos mesmos pixels que o modo aplicativo do Edge já dá.
- **tkinter** — a distribuição Python embutível que empacotamos não o
  inclui, e reconstruir o leitor inteiro como interface de widgets
  nativos dividiria a interface em dois produtos para manter.
- **Uma aba do navegador** (o comportamento anterior) — recusado pelo
  primeiro usuário real: se abre no navegador, não havia por que
  instalar um programa.

Limites honestos: a janela é desenhada pelo Edge, ou seja, é uma
janela de aplicativo, não um programa de widgets nativos; se o Edge
for removido da máquina, o recurso é o navegador padrão (registrado
no log). O instalador continua sem assinatura digital, então o
SmartScreen pode avisar na primeira abertura.
