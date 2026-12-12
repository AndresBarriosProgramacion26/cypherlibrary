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
#    depois abra http://127.0.0.1:8789 — navegue, busque, abra TXT/MD
#    no lugar, baixe PDF/EPUB verificados para seu leitor local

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
| Registros de catálogo assinados (metadados completos, direitos, proveniência) e coleções de curadores assinadas | Leitura interna de PDF/EPUB — arquivos são bytes opacos mais metadados |
| Nós voluntários com política de fixação, persistência em disco, sincronização entre nós e via HTTP | Travessia de NAT ou transporte anônimo |
| Busca local no catálogo replicado (título/autor/etiquetas/metadados, sem diferenciar acentos) | Busca no texto completo das obras |
| Ligação entre edições, deduplicação por hash, CLI completa | Incentivos de replicação, provas de armazenamento ou rede pública |
| Endurecimento contra pares hostis: validação estrutural, montagem verificada antes de fixar, limites de tamanho, orçamento de disco opcional ([revisão adversarial](docs/ADVERSARIAL_REVIEW.md), em inglês) | Listas de confiança de curadores ou filtro de spam além dos limites de ingestão |
| Descoberta de pares sem registro central: anúncios de pares assinados e com validade, propagados entre prateleiras, diretórios de pares assinados escolhidos pelo leitor, CLI `announce`/`peers`/`sync-known` | Uma rede pública ou voluntários ainda — a descoberta está provada entre nós de teste, não é uma rede viva |
| Um leitor local (primeira fatia da v0.2): navegar/buscar na sua prateleira pelo navegador, páginas de coleções e curadores, TXT/MD no lugar, download verificado de PDF/EPUB, só loopback por padrão com proteção contra DNS rebinding, metadados não confiáveis do catálogo escapados | Progresso de leitura, marcadores, renderização de PDF/EPUB no lugar, ou buscar uma obra só-no-catálogo ao clicar — sincronizar continua sendo ação explícita do operador |
| 70 testes passando e demonstração de ponta a ponta | Qualquer servidor central, conta ou botão de apagar |

**Estado:** ~28% rumo à v1.0, definida como software completo
(semente, endurecimento adversarial, primeiras fatias de descoberta
e do leitor prontas). O ciclo central — adicionar, catalogar,
replicar, sobreviver à origem, verificar — funciona e está testado.
Uma rede viva de muitos voluntários é a meta pós-1.0.
Veja o [roteiro](ROADMAP.md) (em inglês) e o
[modelo de ameaças](docs/THREAT_MODEL.md) (em inglês).

## Licença

MIT. Veja [LICENSE](LICENSE).
