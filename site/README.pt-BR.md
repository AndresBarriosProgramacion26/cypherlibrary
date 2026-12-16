# CypherLibrary (LIV) — site

**Livros livres, guardados por todos.**

Esta pasta é o site estático da CypherLibrary (LIV). Ele foi ao ar
quando a v1.0 fechou: a aceitação final de uso humano passou, o
passe adversarial e as personas de clientes ocultos foram
registrados, e as falhas encontradas foram corrigidas e
reverificadas. A cópia publicada é a raiz da branch órfã
`gh-pages`; esta pasta é a fonte dela.

## O que tem aqui

- `index.html` — a página inteira: um arquivo só, estilos embutidos,
  serifada do sistema, fundo escuro profundo com dourado antigo. Sem
  fontes, scripts, imagens, rastreadores nem qualquer pedido de rede,
  para continuar leve num celular barato e funcionar a partir de uma
  cópia local.
- `classics.json` — a prateleira de clássicos como dados: as mesmas
  17 obras (13 clássicos, um deles em cinco tomos) de
  `classics-fetch-list.json`, na raiz do repositório, sem os
  endereços-fonte, para a página não carregar nada de fora. Licença e
  proveniência de cada cópia ficam naquela lista e em
  `cypherlibrary/classics.py`.
- `books/` — as 17 obras em domínio público em si, um arquivo por
  obra, idênticas byte a byte aos hashes fixados em
  `classics.json`. Cada card da prateleira liga para o seu arquivo,
  para o visitante abrir ou baixar o livro direto da página.
- `.nojekyll` — avisa o recurso Pages da hospedagem para servir os
  arquivos exatamente como estão.

A página diz os limites com clareza: "incensurável" é uma direção,
não um feitiço — se nenhum nó guardar uma obra, ela desaparece. A
seção do navegador descreve o nó leve em WebRTC como planejado;
esta página, por si, não conecta com nenhum par — os livros baixam
dela como arquivos comuns.

## Passos para publicar (feito na v1.0; repita para atualizar)

1. Confirme que a v1.0 está completa e que a aceitação final passou
   (instalar do zero, usar como leitor não técnico, segundo nó,
   origem desligada, obra ainda legível e conferível pelo hash).
2. Junte esta pasta à branch principal e envie.
3. Publique o conteúdo desta pasta na raiz da branch órfã
   `gh-pages` e aponte o Pages para ela ("publicar a partir de uma
   branch": branch `gh-pages`, pasta `/`). A publicação a partir de
   branch só aceita a raiz ou `/docs` como pasta-fonte, então a
   própria `site/` não pode ser a fonte; a `gh-pages` carrega
   exatamente estes arquivos.
4. Espere a primeira publicação e abra o endereço publicado,
   conferindo numa tela estreita de celular e também no computador:
   o slogan diz exatamente "Livros livres, guardados por todos.", a
   prateleira mostra 13 clássicos / 17 obras, e a página não faz
   nenhum pedido externo.
5. Só anuncie o endereço depois dessa conferência.

Se a lista de clássicos mudar antes da publicação, atualize primeiro
`classics-fetch-list.json` e depois espelhe a mudança aqui —
`tests/test_site_ready.py` falha quando as contagens divergem.
