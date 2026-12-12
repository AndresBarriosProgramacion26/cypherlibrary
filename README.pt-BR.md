# CypherLibrary — A Biblioteca Incensurável

**Uma biblioteca que ninguém consegue queimar.**

Livros desaparecem de jeitos comuns: uma editora fecha, uma plataforma
retira um título do catálogo, um servidor é apreendido, um país proíbe
uma obra, um arquivo apodrece no único disco que o guardava. A
CypherLibrary é uma biblioteca sem prédio e sem dono. Cada obra é
identificada pela impressão digital do seu conteúdo, descrita num
catálogo que voluntários replicam, e guardada em pedaços verificáveis
nas prateleiras de quem escolher preservá-la. Derrube uma prateleira e
a obra continua nas outras. Não há um interruptor central para desligar,
porque não há centro.

> **Uma biblioteca não é um lugar. É a promessa de que cópias existem,
> e um jeito de provar que elas são verdadeiras.**

Sem empresa. Sem servidor central. Sem contas. Só hashes, assinaturas
e voluntários.

## Como funciona — em 3 passos

1. **Adicione uma obra.** Um livro ou documento (PDF, EPUB, TXT, MD,
   qualquer arquivo) é dividido em blocos verificáveis e nomeado pelo
   hash do conteúdo (`cl1-<sha256>`). O mesmo arquivo sempre recebe o
   mesmo nome, em todos os nós, então duplicatas se fundem sozinhas.
2. **Catalogue.** Um registro assinado descreve a obra — título, autor,
   ano, idioma, edição, ISBN/DOI quando houver, licença e direitos,
   proveniência, etiquetas. A assinatura é uma chave local, não uma
   conta: leitores seguem curadores por pseudônimo, e qualquer pessoa
   pode publicar um registro concorrente ou corrigido da mesma obra.
3. **Voluntários guardam cópias.** Os nós espalham o catálogo entre si
   e fixam as obras ou coleções que escolhem preservar. O leitor busca
   na cópia local do catálogo — sem servidor de busca — e obtém a obra
   de qualquer nó que a tenha, verificando cada bloco contra seu hash
   antes de entregar uma única página.

## O limite honesto

"Incensurável" é uma direção, não um feitiço. **Se nenhum nó guardar
uma obra, ela desaparece.** O que este desenho remove é o ponto único
de remoção: nenhum escritório para invadir, nenhuma conta para banir,
nenhum servidor cuja apreensão apague o acervo, nenhum botão global de
apagar. Cada voluntário escolhe o que o próprio nó hospeda; ninguém
pode ser forçado a guardar uma obra, e ninguém pode impedir os outros
de guardá-la. Uma obra sobrevive exatamente enquanto pelo menos uma
pessoa, em algum lugar, mantiver uma cópia — o desenho só torna manter
cópias barato, verificável e difícil de erradicar.

## Experimente (menos de 5 minutos)

Requer Python 3.10+.

```bash
# a partir de uma cópia deste projeto:
python -m venv .venv && .venv/bin/pip install -r requirements.txt

# 1. Testes e demonstração completa
.venv/bin/python -m pytest tests/ -v
.venv/bin/python scripts/demo.py

# 2. Monte sua prateleira e adicione uma obra
.venv/bin/python -m cypherlibrary.cli --data ./prateleira add livro.pdf \
    --title "Um Título" --author "Um Autor" --year 1911 \
    --language pt --license "Domínio público" --tags "classicos,historia"

# 3. Busque no catálogo local e recupere uma cópia verificada
.venv/bin/python -m cypherlibrary.cli --data ./prateleira search "um título"
.venv/bin/python -m cypherlibrary.cli --data ./prateleira get cl1-<hash> --out livro.pdf

# 4. Leia sua prateleira no navegador (só local, funciona offline)
.venv/bin/python -m cypherlibrary.cli --data ./prateleira read
#    depois abra http://127.0.0.1:8789 — navegue, busque, abra TXT/MD e
#    EPUB (como texto simples extraído) no lugar, baixe PDF verificado

# 5. Sirva sua prateleira para outros nós, ou sincronize de um par
.venv/bin/python scripts/run_node.py --data ./prateleira --port 8788
.venv/bin/python -m cypherlibrary.cli --data ./outra sync http://<host-do-par>:8788
```

A demonstração prova a promessa central numa única execução: a obra é
adicionada a um nó, replica para três, a origem sai do ar, um leitor
recupera a obra íntegra e verificada de um nó sobrevivente, um nó que
chegou depois e nunca viu a origem passa a servi-la, e um bloco
adulterado é rejeitado.

## O que a v0.1 é — e o que não é

| A v0.1 tem | A v0.1 NÃO tem |
| ---------- | --------------- |
| Obras endereçadas por conteúdo, blocos com manifesto e raiz de Merkle, rejeição de adulteração | Um aplicativo leitor polido e instalável — o leitor web local abaixo é a primeira fatia |
| Registros de catálogo assinados (metadados completos, direitos, proveniência) e coleções de curadores assinadas | Renderização do layout de PDF/EPUB no lugar — ambos abrem como texto simples extraído (abaixo); sem layout, imagens ou links |
| Nós voluntários com política de fixação, persistência em disco, sincronização entre nós e via HTTP | Hole punching, relays ou transporte anônimo (o mapeamento de porta abaixo é a primeira fatia de travessia) |
| Busca local no catálogo replicado (título/autor/etiquetas/metadados, sem diferenciar acentos), estreitada por filtros facetados (`search --language/--format/--tag/--author/--year-from/--year-to/--curator/--held-only`, ou os campos de filtro do leitor; só os filtros já navegam por aquela fatia, uma obra sem ano declarado nunca é chutada para dentro de um intervalo de anos, e filtro malformado é erro, não resultado vazio), mais busca no texto completo dentro das obras TXT/MD/EPUB/PDF detidas (`search --full-text`, ou a caixa "inside held works" do leitor): todos os termos precisam casar, sem diferenciar acentos, trecho com localização de capítulo/página, varredura limitada que avisa quando parou cedo, com o texto extraído guardado num índice local persistente (`fulltext_index.json`, só dado derivado: nunca sincronizado nem empacotado, descartado quando a obra sai da prateleira, apagar perde só velocidade); obras só-no-catálogo nunca são buscadas para pesquisar nelas | Os campos das facetas são afirmações do curador (só a chave do curador é a da própria assinatura), o índice é um cache limitado (2.000 obras / 20 milhões de caracteres, os mais antigos saem primeiro) e não um índice invertido de todo o catálogo, e PDF escaneado não tem texto para achar |
| Ligação entre edições, deduplicação por hash, CLI completa | Incentivos de replicação, provas de armazenamento ou rede pública |
| Endurecimento contra pares hostis: validação estrutural, montagem verificada antes de fixar, limites de tamanho, orçamento de disco opcional ([revisão adversarial](docs/ADVERSARIAL_REVIEW.md), em inglês) | Filtro de spam além dos limites de ingestão, da lista local de curadores bloqueados e dos limites de taxa ao servir abaixo — ainda sem reputação ou listas compartilhadas |
| Descoberta de pares sem registro central: anúncios de pares assinados e com validade, propagados entre prateleiras, diretórios de pares assinados escolhidos pelo leitor, CLI `announce`/`peers`/`sync-known`, e arquivos de diretório (`export-directory`/`import-directory`) que um voluntário pode entregar a outro — assinatura do publicador e cada entrada verificadas, importar não conecta em nada, e o seu próprio anúncio fica fora do diretório que você publica (salvo se você pedir), para não ligar sua chave de curador ao endereço da sua prateleira | Uma rede pública ou voluntários ainda — a descoberta está provada entre nós de teste, não é uma rede viva |
| Um leitor local: navegar/buscar na sua prateleira pelo navegador, páginas de coleções e curadores, TXT/MD no lugar, EPUB no lugar como texto simples extraído na ordem de leitura (a marcação é analisada só para recuperar as palavras: sem scripts, imagens, links ou layout; capítulos ruins são pulados com um aviso, declarações de entidades recusadas), PDF no lugar como o texto que suas páginas mostram, na ordem da árvore de páginas e decodificado pelo mapa ToUnicode de cada fonte (só operadores de exibição de texto são lidos — sem ações, anotações ou links; descompressão limitada, páginas ruins avisadas, PDF escaneado informa honestamente que não há texto extraível), download verificado de PDF/EPUB, progresso de leitura/marcadores guardados só na sua máquina (nunca sincronizados; salvar exige token de formulário), só loopback por padrão com proteção contra DNS rebinding, metadados não confiáveis do catálogo escapados | Layout ou imagens de PDF/EPUB no lugar (a leitura no lugar é texto simples), aplicativo instalável, ou buscar uma obra só-no-catálogo ao clicar — sincronizar continua sendo ação explícita do operador |
| Busca retomável multipar: obras que nenhum par completa ficam pendentes (blocos verificados guardados com limites próprios, nunca servidas como detidas) e retomam de qualquer par buscando só os blocos que faltam; `sync` aceita várias URLs de pares de uma vez | Requisições de blocos em paralelo ou agendamento pelo bloco mais raro — a busca é sequencial por bloco |
| Pacotes de catálogo: `export-catalog`/`import-catalog` movem registros, coleções, manifestos e anúncios de pares válidos por arquivo (início sem rede, backup, entrega de coleção inicial) — sem bytes das obras, sem chaves; a importação verifica entrada por entrada e não fixa/busca/conecta nada. Importação em massa: `add-many <pasta>` planeja uma pasta de obras EPUB/PDF/TXT/MD (simulação primeiro: títulos/licenças listados, recusas explicadas, links simbólicos/ocultos/duplicados recusados) e só assina/fixa com `--apply`; os direitos declarados pelo próprio arquivo vencem um `--license` compartilhado. Listas de busca: `fetch-list <lista.json>` monta uma prateleira inicial a partir de obras já numa coleção pública/aberta existente — uma lista de URLs do curador com título/autor/licença afirmados (e um `sha256` opcional fixando os bytes exatos); a simulação não conecta nem assina nada, o `--apply` busca só via HTTPS (endereços privados/LAN e redirecionamentos HTTPS→HTTP recusados), com limites de tamanho, conferindo se os bytes batem com o formato e o hash declarados, e pula qualquer obra cujos direitos não estejam declarados em lugar nenhum | Um catálogo embutido de coleções — quem fornece a lista é o curador, e um nome DNS que resolve para dentro da sua rede não é detectado, então só busque listas de curadores em quem você confia |
| Controle do operador: política de fixação persistente (`policy set --language/--tag/--format/--curator/--collection/--max-work-mb`) que a sincronização obedece, orçamento de disco `--max-storage-mb` na CLI, `unpin` que poda os blocos e não é desfeito pela próxima sincronização, e um [guia do operador](docs/OPERATOR.md) (em inglês) | Uma política capaz de julgar conteúdo — idioma/etiqueta/formato são metadados afirmados pelo curador, então só os filtros por curador/coleção não podem ser falsificados por um spammer |
| Preenchimento por metadados do EPUB/PDF: `add livro.epub --use-epub-metadata` / `add livro.pdf --use-pdf-metadata` leem os campos do próprio livro (Dublin Core; no PDF, XMP primeiro e o dicionário Info completando lacunas) para o registro que você assina; opções explícitas vencem, arquivos hostis (DTD/expansão de entidades, metadados enormes, caminhos que escapam) são recusados, e a data de criação do arquivo PDF e o software que o produziu nunca viram ano ou autor da obra | Confiar nas afirmações do próprio livro — direitos/metadados extraídos são copiados literalmente para o curador conferir antes de assinar, não são fatos verificados |
| Diagnóstico de alcançabilidade e mapeamento de porta: `check-address <url>` classifica um endereço (loopback/LAN privada/NAT de operadora/público/DNS) e sonda o `/info` dele — conectando só no endereço que você digita, redirecionamentos recusados, resposta limitada — o `announce` avisa antes de você publicar um endereço que os pares não conseguem usar, e o `map-port` pede explicitamente ao roteador de casa (UPnP) que encaminhe a porta da prateleira por um prazo limitado (1 minuto a 24 horas, nunca permanente, só portas não privilegiadas, porta já mapeada é relatada e nunca roubada) e mostra o endereço para anunciar; `unmap-port` remove. As respostas do roteador são tratadas como hostis: respostas SSDP só são aceitas do endereço que alegam, descrições/SOAP têm limites de tamanho, DTDs e URLs de controle para outro host são recusadas | Travessia além de um roteador de casa — NAT de operadora e NAT duplo ainda a derrotam (o resultado avisa em vez de alegar sucesso), e ainda não há hole punching, relay ou NAT-PMP/PCP; o próprio UPnP não tem autenticação, então qualquer aparelho na LAN pode pedir ao roteador para abrir portas — desative o UPnP e encaminhe manualmente se isso não for aceitável. Uma checagem da sua própria LAN não prova o caminho da internet (limites de hairpin), então cheque de outra rede |
| Saúde de replicação: `health` lista primeiro as obras com menos cópias conhecidas (órfãs e em risco, com sugestão de adotar/manter fixada), contando esta prateleira mais as fontes vistas servindo blocos verificados nos últimos 30 dias durante a sincronização; uma prateleira que só lista o manifesto aparece como alegando, nunca é contada, e uma alegação nova não renova um avistamento antigo de serviço | Uma garantia — as contagens são de fontes que esta prateleira viu, não de nós independentes provados; um operador atrás de muitos endereços infla os números e prateleiras nunca encontradas são invisíveis |
| Lista de curadores bloqueados: `trust block <chave-do-curador>` recusa os registros e coleções de um spammer conhecido na sincronização e na importação de pacotes, apaga os já guardados (a busca e o leitor param de mostrá-los; esta prateleira para de repassá-los) e descarta parciais pendentes que ninguém mais atesta; persistida em `trust.json`, um arquivo corrompido para o nó em vez de desbloquear em silêncio. A busca (`search`) e a página do curador no leitor mostram a chave para bloquear, e bloquear a própria chave é recusado. `trust export <arquivo>` publica a sua lista como arquivo assinado (`cypherlibrary-blocklist/1`); `trust import <arquivo>` mostra uma prévia da lista de outro operador (quem publicou, quantas chaves são novas) e não bloqueia nada até `--apply`, e mesmo assim a sua chave e a de quem publicou são puladas | Uma cura para spam — adotar é escolha sua, porque a assinatura prova quem publicou a lista, não que as entradas merecem bloqueio (uma lista hostil aplicada às cegas seria uma ferramenta de censura); bloqueia uma chave, não uma pessoa; um spammer pode criar uma chave nova, e obras já fixadas continuam fixadas até você usar `unpin` |
| Limites de taxa ao servir: uma prateleira alcançável limita cada IP cliente e todos os clientes juntos (pedidos de catálogo com orçamento pequeno, blocos com orçamento generoso), responde o excesso com `429` + `Retry-After` e limita as threads simultâneas (`503` quando cheio); o cliente de sincronização desta biblioteca espera o ritmo (com limite) para sincronizações honestas completarem, e loopback é isento salvo com `--rate-limit-loopback` (use atrás de um proxy reverso na mesma máquina); `--no-rate-limit` desliga para uma LAN confiável | Uma garantia de banda — os limites prendem a taxa de pedidos, não o total de um dia, e uma inundação ainda pode gastar o orçamento global e deixar pares honestos esperando até parar |
| Revogação e rotação de chave de curador: `key revoke [--successor <chave>]` assina com a sua própria chave de curador uma declaração de que uma chave vazada está morta — ela se propaga na sincronização e viaja nos pacotes de catálogo, e as prateleiras que a aprendem recusam e apagam tudo que aquela chave assinou (obras fixadas ficam; registros de outros curadores não são tocados) sem ninguém digitar uma entrada na lista de bloqueio. `key rotate <chave-sucessora>` é a sucessão planejada: o material que a chave antiga já assinou continua bem-vindo, qualquer coisa datada depois é recusada, e o `add` se recusa a assinar com uma chave morta. A revogação é terminal — nenhuma declaração posterior gira uma chave revogada de volta à vida — e a página do curador no leitor mostra a revogação/rotação e a sucessora | Prova de quem assinou — quem tiver a chave (dono ou ladrão) pode revogá-la ou girá-la, e a primeira declaração a chegar a uma prateleira vence; as datas dos registros são alegadas por quem assina, então depois de uma rotação um ladrão pode retrodatizar lixo (a revogação é a ferramenta para comprometimento), e uma prateleira que nunca sincroniza com outra que aprendeu a declaração nunca a aprende. Ainda não há sucessora pré-comprometida nem chave de recuperação |
| Atualizações assinadas de coleções: `collection publish --name "..." <ids>` assina a versão 1 de uma série e `collection update <série> --add/--remove <id>` assina a próxima versão nomeando a que substitui; as prateleiras guardam todas as versões como histórico, o leitor mostra a atual (versões antigas avisam e apontam para a nova) e repetir uma versão antiga nunca faz a lista voltar atrás. Quem segue fixa o ID de seguir (`cl1ser-...@<chave-do-curador>`, de `collection list`) em `policy set --collection` e recebe as atualizações na sincronização — a chave faz parte dele, então uma série copiada por outra chave não sequestra seguidores; um ID de versão fixa só aquela versão. Coleções assinadas antes do versionamento continuam verificando e podem ser sucedidas. Duas versões assinadas diferentes alegando ser a mais nova são uma bifurcação: sinalizada, sem nenhuma ser mostrada ou fixada como atual | Um jeito de resolver uma bifurcação no lugar — o curador publica uma série nova; e uma chave roubada pode assinar uma bifurcação ou atualização hostil até ser revogada |
| Transporte anônimo, primeira fatia: `sync --proxy socks5://127.0.0.1:9050` (e `sync-known --proxy ...`) roteia cada conexão por um proxy SOCKS5 local — a interface que o cliente de uma rede de anonimato oferece — em vez de discar os pares diretamente. Os nomes são resolvidos pelo proxy, nunca localmente, então endereços `.onion` de prateleiras funcionam e os nomes dos pares ficam fora do DNS local; redirecionamentos ficam dentro do proxy, variáveis de ambiente de proxy não desviam o tráfego, e um proxy morto ou que recusa falha fechado: nada volta a uma conexão direta que revelaria o endereço escondido. Uma prateleira também pode ser servida em loopback atrás do encaminhamento de uma rede de anonimato e anunciada pelo seu endereço `.onion` (veja o guia do operador, em inglês) | Anonimato por si só — quem decide isso são as propriedades da rede do proxy, e sincronizar em HTTP puro pelo proxy ainda é legível pela saída do proxy, salvo se o endereço do par for `.onion` ou HTTPS; só proxies sem autenticação são suportados, `fetch-list`/`check-address` ainda não usam o proxy, e elos cifrados entre pares por padrão continuam no roteiro |
| Promessas de preservação: `pledge add <id-de-seguir> [--until AAAA-MM-DD]` compromete esta prateleira a manter as obras de uma coleção — enquanto ativa, a sincronização fixa as obras mesmo quando a política ou um `unpin` anterior as recusaria (o ID de seguir acompanha as atualizações do curador; um ID de versão mantém só aquela versão), o `unpin` recusa obras prometidas até a promessa ser removida ou expirar, e `pledge list`/`health` dizem claramente se cada promessa está sendo cumprida (cumprindo / incompleta com as obras faltantes nomeadas / desconhecida / bifurcada / expirada). Persistida em `pledges.json`, com falha fechada como a política | Prova para qualquer outra pessoa — a promessa é local e não assinada, não se propaga; o orçamento de disco, a lista de bloqueio e a revogação de chave continuam valendo, e uma série bifurcada não seleciona nada até o curador resolvê-la |
| 298 testes passando e demonstração de ponta a ponta | Qualquer servidor central, conta ou botão de apagar |

**Estado:** ~56% rumo à v1.0, definida como software completo
(semente, endurecimento adversarial, descoberta com arquivos de diretório de pares,
leitor com progresso/marcadores locais, busca retomável multipar,
pacotes de catálogo, política do operador, preenchimento por
metadados do EPUB/PDF, importação em massa de pasta, listas de busca, leitura de EPUB/PDF no lugar e
diagnóstico de alcançabilidade, mapeamento de porta UPnP e primeiras fatias da saúde de replicação, da lista de curadores bloqueados, dos limites de taxa ao servir, da busca no texto completo, da busca facetada no catálogo, da revogação/rotação de chave de curador, das atualizações assinadas de coleções, das promessas de preservação, da sincronização via proxy SOCKS5 e de um índice persistente de texto completo prontos). O ciclo central — adicionar, catalogar,
replicar, sobreviver à origem, verificar — funciona e está testado.
Uma rede viva de muitos voluntários é a meta pós-1.0.
Veja o [roteiro](ROADMAP.md) (em inglês) e o
[modelo de ameaças](docs/THREAT_MODEL.md) (em inglês).

## Licença

MIT. Veja [LICENSE](LICENSE).
