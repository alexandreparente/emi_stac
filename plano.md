# Desenvolvimento do plugin emiSTAC para QGIS

> Revisão 3 (dez/2026). Esta versão corrige premissas da versão anterior com base na API PyQGIS publicada (3.44 / 4.x). As principais mudanças estão resumidas na seção 0.

## 0. Resumo das mudanças em relação à versão anterior

- Versão mínima definida: QGIS 3.44 (primeira versão em que `QgsStacController` está exposto ao Python), com compatibilidade obrigatória com QGIS 4.x (Qt6).
- `QgsStacController` não possui método de pesquisa (`/search`), filtros nem paginação. A pesquisa passa a ser construída pelo plugin (seção 7.1).
- Filtro de nuvens e pesquisa por geometria exigem CQL2 e/ou POST, fora do alcance do `QgsStacController`. Definida estratégia com detecção de capacidades do catálogo e filtro no cliente como alternativa (seções 4.4, 4.5 e 7.1).
- `QgsBlockingNetworkRequest` fica restrito a requisições de metadados (JSON). Downloads de assets passam a usar um downloader próprio sobre `QgsNetworkAccessManager`, que grava em disco por blocos e aplica `authCfg`, usuário/senha e cabeçalhos num único caminho, igual em 3.44 e 4.x (seção 6.2).
- Revisão 3: documentado como o QGIS 4.4 baixa assets (`QgsStacDownloadAssetsDialog`, privado) e por que o plugin não copia esse método (seção 6.1).
- Conexões criadas somente pelo usuário na interface do QGIS. Não há diálogo de conexão STAC exposto no PyQGIS; o botão Nova conexão chama `iface.openDataSourceManagerPage("stac")`, e a lista é atualizada manualmente ou ao reativar a Dock (seção 3.2).
- Autenticação ampliada: conexões podem ter `authCfg`, usuário/senha e cabeçalhos HTTP; o GDAL não herda o `authcfg` do QGIS (seção 3.4).
- Models próprios, construídos a partir do JSON STAC, desacoplados dos objetos `QgsStac*` (seção 8).
- Removidos `resources.qrc`/`resources_rc.py` (sem `pyrcc` no Qt6) e `task_manager.py` (redundante com `QgsApplication.taskManager()`).
- Incluída fase 0 de prova de conceito e nova ordem de implementação (seção 11).
- Explicitado o diferencial do plugin frente ao suporte STAC nativo do QGIS (seção 1.1).
- Revisão 3: código integralmente em inglês, comentários sintéticos e sem comentários óbvios (seção 9.1).
- Revisão 3: adotados e adaptados `.pre-commit-config.yaml`, `helper.py` e a configuração do Ruff (seção 9.2).
- Revisão 3: estrutura plana, em que a raiz do repositório é o pacote `emi_stac` (seção 8).
- Revisão 3: código único para QGIS 3.44 e 4.x, com enums e funções comuns a Qt 5.15 e Qt6 (seção 9.3); `supportsQt6` substituído por `qgisMaximumVersion=4.99`.

## 1. Objetivo

Desenvolver um plugin para o QGIS denominado **emiSTAC**, destinado à pesquisa, visualização, consulta, download e carregamento de imagens e outros recursos (assets) disponibilizados por catálogos STAC (SpatioTemporal Asset Catalog).

O plugin deverá utilizar prioritariamente a infraestrutura e as classes nativas do QGIS, especialmente PyQGIS, para gerenciar conexões, realizar consultas, acessar recursos, gerenciar autenticação, executar downloads e carregar dados no projeto. Quando a API nativa não oferecer a funcionalidade necessária (por exemplo, pesquisa com filtros STAC), o plugin implementará apenas a parte faltante, reutilizando a infraestrutura de rede e autenticação do QGIS.

A interface deverá ser integrada ao ambiente do QGIS por meio de uma **Dock Widget**, permitindo que o usuário trabalhe simultaneamente com o mapa e os resultados das pesquisas.

O desenvolvimento deverá priorizar uma arquitetura modular, extensível e de fácil manutenção, com separação clara entre interface gráfica, regras de negócio, comunicação com serviços STAC, gerenciamento de arquivos e funcionalidades auxiliares.

### 1.1. Diferencial em relação ao suporte STAC nativo

Desde o QGIS 3.40 há navegação STAC no Navegador, e desde o 3.42 o Gerenciador de Fontes de Dados permite pesquisar, filtrar por extensão e tempo e exibir footprints. O emiSTAC não deve reproduzir essas funções; seu valor está em:

- Fluxo de trabalho contínuo em uma Dock, sem diálogos modais.
- Miniaturas e metadados resumidos na lista de resultados.
- Filtro de cobertura de nuvens.
- Pesquisa por geometria de feição selecionada.
- Composição em cor natural (VRT) com um clique.
- Tela de detalhes com a relação completa de assets, download e carregamento.

### 1.2. Versão-alvo

- Versão mínima: **QGIS 3.44** (`qgisMinimumVersion=3.44` no `metadata.txt`).
- Compatibilidade obrigatória com **QGIS 4.x** (Qt6/PyQt6): `qgisMaximumVersion=4.99` no `metadata.txt`. A chave `supportsQt6` foi abandonada pelo QGIS e não deve ser usada.
- Python alvo: 3.10 ou superior (`target-version = "py310"`).
- Testes executados nas duas pontas: imagem Docker `qgis/qgis:release-3_44` (mínima) e a imagem 4.x mais recente (`latest`), via `python helper.py pytest all`.
- Um único código-fonte para QGIS 3.44 (Qt 5.15) e QGIS 4.x (Qt6), usando apenas enums e funções comuns às duas versões (seção 9.3).
- Toda chamada a método marcado como "added in" posterior à versão mínima deve ser protegida por verificação de versão (`Qgis.QGIS_VERSION_INT`).

## 2. Interface e integração com o QGIS

Implementar a interface principal como uma Dock Widget, integrada à estrutura de painéis do QGIS.

Requisitos:

- Disponibilizar um botão na barra de ferramentas do QGIS para exibir e ocultar a Dock.
- Permitir que a Dock seja posicionada, redimensionada e encaixada conforme os recursos nativos do QGIS.
- Utilizar componentes visuais e padrões de interação do próprio QGIS (ex.: `QgsMapLayerComboBox`, `QgsDateTimeEdit`, `QgsCollapsibleGroupBox`, `QgsMessageBar`).
- Manter a interface responsiva durante pesquisas, consultas e downloads.
- Implementar suporte à internacionalização (i18n), utilizando os mecanismos nativos do QGIS (`QCoreApplication.translate` / `self.tr`, `QTranslator` carregado conforme a localidade do QGIS).
- Escrever os textos-fonte em inglês (seção 9.1); o inglês é, portanto, o idioma padrão e não exige arquivo de tradução.
- Disponibilizar inicialmente tradução para português (pt_BR).
- Permitir a inclusão de novos idiomas apenas adicionando arquivos `.ts`/`.qm`, sem alterações na lógica do plugin.
- Ícones carregados por caminho de arquivo (`os.path.join(os.path.dirname(__file__), ...)`) ou ícones do tema do QGIS (`QgsApplication.getThemeIcon`), sem `resources.qrc`.

## 3. Integração com o gerenciamento nativo de conexões do QGIS

O plugin emiSTAC deverá utilizar as conexões STAC previamente cadastradas pelo usuário no próprio QGIS, integrando-se à infraestrutura nativa da aplicação.

**Não implementar um gerenciador próprio de conexões, nem duplicar mecanismos de cadastro, armazenamento ou edição de conexões.**

### 3.1. Listagem de conexões existentes

Disponibilizar um campo para selecionar uma conexão STAC entre aquelas já cadastradas no QGIS.

API a utilizar (disponível desde 3.40):

- `QgsStacConnection.connectionList()` para obter os nomes das conexões.
- `QgsStacConnection.connection(nome)` para obter um `QgsStacConnection.Data`, com os campos `url`, `authCfg`, `username`, `password` e `httpHeaders`.
- `QgsStacConnection.selectedConnection()` / `setSelectedConnection()` para lembrar a última conexão usada, mantendo coerência com o QGIS.

Ao iniciar o plugin ou atualizar a lista, deverá identificar as conexões disponíveis e apresentá-las ao usuário. Os dados da conexão devem ser lidos no momento do uso, nunca copiados para as configurações do plugin.

### 3.2. Nova conexão

As conexões STAC são criadas, editadas e removidas exclusivamente pelo usuário, na interface do QGIS. O plugin apenas usa as conexões existentes. No máximo, oferece um botão **Nova conexão** que leva o usuário à interface nativa do QGIS; não há formulário, cadastro ou edição de conexões no plugin.

O diálogo nativo de conexão (`QgsStacConnectionDialog`) e a página STAC (`QgsStacSourceSelect`) são privados e não estão expostos ao PyQGIS. A forma pública de chegar a eles, conferida no código-fonte das branches `release-3_44` e `master` (4.x), é:

```python
iface.openDataSourceManagerPage("stac")
```

- `QgisInterface.openDataSourceManagerPage()` existe desde o QGIS 3.30 e continua no 4.x.
- `"stac"` é a chave do provedor da página STAC (`QgsStacSourceSelectProvider.providerKey()`), igual em 3.44 e 4.x.
- Isso abre o Gerenciador de Fontes de Dados já na página STAC. O diálogo de conexão é aberto pelo usuário com o botão **Novo** dessa página (um clique a mais).
- Não acionar programaticamente o botão interno (`findChild` pelo nome do widget): depende de nomes privados que podem mudar sem aviso.

Fluxo:

1. O usuário clica em Nova conexão.
2. O plugin chama `iface.openDataSourceManagerPage("stac")`.
3. O usuário clica em Novo e realiza o cadastro na interface original da aplicação.
4. Como o Gerenciador de Fontes de Dados não é modal e não há sinal de alteração de conexões STAC, o plugin atualiza a lista quando a Dock voltar a ser ativada (evento de foco/exibição) e também pelo botão Atualizar.
5. A nova conexão passa a estar disponível para seleção no emiSTAC, preservando a conexão selecionada quando ela ainda existir.

Não desenvolver formulário próprio para cadastro de conexões.

### 3.3. Atualização das conexões

Disponibilizar uma ação para atualizar a lista de conexões, permitindo identificar alterações realizadas pelo usuário no ambiente do QGIS.

A atualização deverá recuperar as configurações diretamente de `QgsStacConnection`, sem manter cópias independentes no plugin. Se a conexão selecionada deixar de existir, limpar coleções e resultados associados.

### 3.4. Autenticação

Respeitar integralmente as configurações de autenticação associadas às conexões cadastradas no QGIS. Uma conexão pode conter:

- `authCfg`: identificador de configuração do `QgsAuthManager`. Aplicar com `QgsStacController.setAuthCfg()` e, nas requisições próprias, com `QgsApplication.authManager().updateNetworkRequest(request, authCfg)`.
- `username` / `password`: autenticação básica gravada na conexão. Aplicar como cabeçalho `Authorization` nas requisições próprias.
- `httpHeaders`: cabeçalhos adicionais (ex.: referer, chaves de API). Aplicar com `QgsHttpHeaders.updateNetworkRequest(request)`.

Acesso a assets via GDAL (`/vsicurl/`, VRT): o GDAL não herda o `authcfg` do QGIS. Para assets protegidos, repassar credenciais por opções de configuração do GDAL (`GDAL_HTTP_HEADERS`, `GDAL_HTTP_AUTH`, `GDAL_HTTP_USERPWD`) aplicadas somente durante a abertura, ou, quando isso não for possível, baixar o asset antes de carregá-lo.

Casos específicos a tratar ou documentar como não suportados:

- Microsoft Planetary Computer: assets exigem assinatura SAS (endpoint de token público). Tratar por meio de um adaptador de assinatura de URLs opcional.
- URLs `s3://` e buckets "requester pays": usar `/vsis3/` com as variáveis AWS do ambiente quando disponíveis, ou o `href` HTTP alternativo (extensão `alternate-assets`) quando existir.

Utilizar `QgsAuthConfigSelect` somente quando houver necessidade de seleção complementar de autenticação (ex.: credenciais para um provedor de assets diferente do catálogo).

Não solicitar novamente credenciais já configuradas na conexão, não armazenar senhas ou tokens nas configurações do emiSTAC e não registrar credenciais em logs (mascarar cabeçalhos `Authorization` e parâmetros de assinatura em URLs).

### 3.5. Princípio de integração

O emiSTAC deverá funcionar como uma extensão das funcionalidades STAC disponíveis no QGIS, e não como um sistema independente de gerenciamento de conexões.

A conexão, sua criação, edição, exclusão e armazenamento permanecem sob responsabilidade do QGIS.

O plugin será responsável por utilizar essas conexões para pesquisar coleções, consultar imagens, recuperar metadados, acessar assets e executar downloads.

**Regra fundamental:** qualquer conexão cadastrada, alterada ou removida pelo usuário no QGIS deverá ser refletida no emiSTAC após a atualização da lista, sem necessidade de recadastrar ou configurar novamente o serviço no plugin.

## 4. Interface de pesquisa

### 4.1. Conexão

Campo para selecionar uma conexão STAC previamente cadastrada no QGIS, com ações para criar nova conexão (seção 3.2) e atualizar a lista (seção 3.3).

Ao selecionar uma conexão, o plugin consulta a raiz do catálogo (landing page) e o endpoint `/conformance` para identificar as capacidades do serviço:

- Catálogo estático ou STAC API.
- Suporte a Item Search (`/search`), GET e POST.
- Suporte à extensão Filter (CQL2 text/JSON).
- Suporte à extensão Query (legada), quando presente.

As capacidades ficam em memória (por sessão) e determinam quais filtros ficam habilitados na interface. Catálogos estáticos não permitem pesquisa espacial ou temporal no servidor; nesses casos, exibir aviso e permitir apenas navegação por coleções e itens.

### 4.2. Coleção

Campo para selecionar uma ou mais coleções disponíveis na conexão selecionada, carregadas em segundo plano (`fetchCollectionsAsync` ou tarefa própria).

A lista deverá ser atualizada dinamicamente conforme a conexão escolhida, com campo de filtro por texto (catálogos podem ter centenas de coleções). Exibir título e identificador da coleção.

### 4.3. Data

Campo para informar uma data específica ou um intervalo temporal, gerando o parâmetro `datetime` no formato RFC 3339 (`inicio/fim`, com suporte a intervalos abertos `../fim` e `inicio/..`). Datas tratadas em UTC.

### 4.4. Enquadramento espacial

Opções para definir a área de interesse:

- Extensão atual do mapa (Canvas).
- Extensão de uma camada carregada no projeto.
- Geometria de uma ou mais feições selecionadas.
- Retângulo desenhado no mapa com uma ferramenta de mapa (`QgsMapToolExtent`).

Regras:

- O `bbox` STAC deve estar em EPSG:4326 (longitude, latitude). Converter extensões com `QgsCoordinateTransform.transformBoundingBox()`, que densifica as bordas.
- Extensões que cruzam o antimeridiano devem ser divididas ou tratadas conforme a especificação STAC (bbox com oeste > leste).
- A pesquisa por geometria (`intersects`) exige POST. Quando o catálogo não suportar POST, usar o `bbox` da geometria e filtrar os resultados no cliente pela interseção com a geometria.
- Geometrias complexas devem ser simplificadas antes do envio para limitar o tamanho da requisição.

### 4.5. Cobertura de nuvens

Controle deslizante (Slider) de 0% a 100%, exibindo o percentual selecionado, para definir a cobertura máxima de nuvens (`eo:cloud_cover`).

Estratégia:

1. Se o catálogo suportar a extensão Filter: enviar `filter=eo:cloud_cover <= N` com `filter-lang=cql2-text` (GET) ou CQL2 JSON (POST).
2. Senão, se suportar a extensão Query: enviar `query` via POST.
3. Senão: filtrar no cliente e informar ao usuário que o filtro é local (o número de resultados por página pode variar).

Itens sem `eo:cloud_cover` não são descartados pelo filtro no cliente; são exibidos com o indicador "sem informação". Desabilitar o controle quando a coleção não declarar a extensão EO, se essa informação estiver disponível.

### 4.6. Limite e paginação

- Campo para o número de itens por página (parâmetro `limit`, padrão 50).
- Seguir o link `rel="next"` (GET ou POST, conforme o link) para carregar mais resultados sob demanda ("Carregar mais"), nunca automaticamente sem limite.
- Exibir `numberMatched`, quando informado pelo catálogo.

### 4.7. Executar pesquisa

Botão para executar a pesquisa com todos os parâmetros. A pesquisa ocorre em segundo plano, pode ser cancelada e, ao iniciar uma nova pesquisa, a anterior é cancelada e seus resultados descartados.

Os parâmetros da última pesquisa (exceto credenciais) podem ser lembrados com `QgsSettings`.

## 5. Pesquisa e apresentação dos resultados

Apresentar os resultados em uma lista baseada em modelo (`QAbstractListModel` + `QListView` com delegate), adequada a centenas de itens.

Cada item deverá apresentar, quando disponível:

- Miniatura (asset com papel `thumbnail`; alternativamente `overview`/`preview`).
- Nome ou identificador do produto.
- Data de aquisição.
- Coleção de origem.
- Percentual de cobertura de nuvens.
- Plataforma/sensor e resolução, quando informados.

As miniaturas são baixadas sob demanda, apenas para os itens visíveis, com fila limitada de downloads simultâneos e cache em memória (e opcionalmente em disco, na pasta de cache do perfil do QGIS). Miniaturas que exigem autenticação usam as mesmas regras da seção 3.4; miniaturas indisponíveis exibem um ícone padrão.

### 5.1. Exibir área da imagem no mapa

Adicionar a geometria do item como feição em uma camada vetorial temporária (memória, EPSG:4326) única do emiSTAC, com atributos id, coleção, data e nuvens. Evitar criar uma camada por item. Oferecer opção para exibir todos os footprints da página de resultados e destacar o item selecionado (`QgsRubberBand` ou `QgsHighlight`).

### 5.2. Visualizar imagem em cor natural

Ordem de preferência para identificar as bandas RGB:

1. Asset com papel `visual` ou chave conhecida (ex.: `visual`, `TCI`), já em RGB: carregar diretamente.
2. Bandas identificadas por `eo:common_name` = `red`, `green`, `blue`, lendo tanto `eo:bands` (STAC 1.0) quanto `bands` (STAC 1.1), no item ou nas `item_assets` da coleção.
3. Mapeamento configurável por coleção (tabela de regras em arquivo JSON do plugin), para coleções sem metadados suficientes.

Montar o VRT com `gdal.BuildVRT(..., separate=True)` a partir de caminhos `/vsicurl/` (ou locais, se baixados). Antes, verificar que as três bandas têm o mesmo CRS; se as resoluções diferirem, definir explicitamente a resolução de saída. Aplicar realce por estiramento de contraste (min/máx ou cumulativo) adequado ao tipo de dado (ex.: reflectância em UInt16).

A preparação (leitura de cabeçalhos remotos e criação do VRT) roda em tarefa; o carregamento da camada roda na thread principal. Se não for possível identificar as bandas, informar o motivo ao usuário.

### 5.3. Visualização detalhada do produto

Abrir uma visualização detalhada dentro da Dock (`QStackedWidget`), substituindo temporariamente a lista de resultados e mantendo os parâmetros e a posição da lista ao retornar.

A tela de detalhes apresenta:

- Imagem ampliada (preview/overview, ou a miniatura quando não houver).
- Identificação e propriedades do produto (tabela chave/valor com todas as `properties`).
- Data de aquisição, coleção, extensão espacial e cobertura de nuvens.
- Extensões STAC declaradas (`stac_extensions`).
- Relação completa dos assets (seção 5.4).
- Ação para copiar a URL do item e abrir o JSON original.

### 5.4. Relação de assets

Para cada asset:

- Chave/nome e título.
- Descrição, quando disponível.
- Tipo de mídia (MIME type) e formato.
- Tamanho (`file:size`), quando informado.
- Papéis (`roles`): thumbnail, overview, visual, data, metadata etc.
- Resolução (`gsd`, `raster:bands`), quando informada.
- Ação para download.
- Ação para carregar no QGIS, quando compatível.

Agrupar visualmente por papel (imagens/bandas, visual, metadados, pré-visualizações, auxiliares). Ação de download apenas para assets baixáveis (seção 6.2). Compatibilidade de carregamento determinada pelo tipo de mídia: COG/GeoTIFF/JP2 (raster), GeoJSON/FlatGeobuf/GeoParquet (vetor), COPC/LAZ (nuvem de pontos), demais apenas download.

## 6. Download e carregamento de assets

### 6.1. Como o QGIS faz (referência, não reutilizável)

Conferido no código da branch `release-4_4` e numa instalação do QGIS 4.4.0:

- O menu "Download Assets…" (Navegador e Gerenciador de Fontes de Dados) abre `QgsStacDownloadAssetsDialog`.
- O diálogo lista apenas os assets com `QgsStacAsset.isDownloadable()` verdadeiro; Zarr e TileDB ficam de fora.
- Para cada arquivo marcado, cria uma `QgsNetworkContentFetcherTask(url, authcfg)` e a entrega ao `QgsApplication.taskManager()`.
- Ao terminar, grava `reply.readAll()` na pasta escolhida e avisa na barra de mensagens.

O que é visível no Python:

| Componente | Visível? |
|---|---|
| `QgsStacDownloadAssetsDialog` | Não (classe privada, `SIP_NO_FILE`) |
| `QgsStacAsset`: `href()`, `isDownloadable()`, `formatName()`, `uri(authcfg)` | Sim |
| `QgsStacItem.assets()` | Sim |
| `QgsStacController` | Sim, mas sem `takeStacObject`; não há como recuperar um objeto avulso pela via assíncrona |
| `QgsNetworkContentFetcherTask` | Sim |
| `QgsFileDownloader` | Sim |

Nenhuma classe STAC de `qgis.gui` está exposta ao Python. Logo, o diálogo nativo não pode ser aberto nem reutilizado pelo plugin.

Disponibilidade na versão mínima (QGIS 3.44), conferida na documentação PyQGIS 3.44 e 4.x:

| Peça | QGIS 3.44 | QGIS 4.x |
|---|---|---|
| `QgsFileDownloader` (com `delayStart`, todos os sinais, `cancelDownload`) | Sim | Sim |
| `QgsNetworkContentFetcherTask(url, authcfg)` | Sim; parâmetro `headers` só a partir de 3.44.8 | Sim |
| `QgsStacItem.assets()` | Sim (classe exposta ao Python desde 3.44) | Sim |
| `QgsStacAsset.href()`, `formatName()`, `isCloudOptimized()` | Sim | Sim |
| `QgsStacAsset.uri()` | Sim, mas sem parâmetro | Sim, com `uri(authcfg)` (desde 4.0) |
| `QgsStacAsset.isDownloadable()` | **Não** (desde 4.0) | Sim |
| `QgsStacController` sem `takeStacObject` | Igual | Igual |

Consequência: para manter um único código (seção 9.3), o plugin não chama `isDownloadable()` nem `uri(authcfg)`. A regra de "baixável" e a inclusão do `authcfg` na URI da camada são implementadas pelo próprio plugin e funcionam igualmente em 3.44 e 4.x.

O método do diálogo não deve ser copiado: `readAll()` faz o arquivo inteiro passar pela memória, inviável para COGs e bandas de centenas de MB. O mesmo vale para `QgsNetworkContentFetcherTask` e `QgsBlockingNetworkRequest`.

### 6.2. Downloads no emiSTAC

Um único caminho de download, igual em QGIS 3.44 e 4.x, para todos os tipos de conexão: um downloader próprio (`core/download_service.py`) sobre `QgsNetworkAccessManager`.

**Por que não `QgsFileDownloader`:** ele grava em disco e funciona (foi testado), mas aplica apenas `authcfg`. Conexões com usuário/senha ou cabeçalhos HTTP exigiriam um segundo caminho. Para manter um só código, ele não é usado.

**Funcionamento:**

```python
request = QNetworkRequest(QUrl(href))
apply_connection_auth(request, connection)  # utils/authentication.py
reply = QgsNetworkAccessManager.instance().get(request)
reply.readyRead.connect(lambda: part_file.write(reply.readAll()))  # chunk only
reply.downloadProgress.connect(on_progress)
reply.finished.connect(on_finished)
```

- Credenciais aplicadas pela mesma função usada nas requisições de metadados (seção 3.4):
  - `authCfg`: `QgsApplication.authManager().updateNetworkRequest(request, auth_cfg)`.
  - Usuário e senha: cabeçalho `Authorization: Basic <base64(usuário:senha)>`.
  - Cabeçalhos HTTP: `QgsHttpHeaders.updateNetworkRequest(request)`.
- Não criar `authcfg` temporário para usuário e senha: isso grava no banco de autenticação do QGIS e pode pedir a senha mestra.
- `readyRead` grava cada bloco recebido num `QFile` aberto em modo escrita; o arquivo nunca passa inteiro pela memória. `readAll()` aqui lê apenas o que já chegou ao buffer.
- `downloadProgress` atualiza o progresso; `reply.abort()` cancela.
- `finished` verifica `reply.error()` e o código HTTP (`QNetworkRequest.Attribute.HttpStatusCodeAttribute`) antes de concluir.
- Redirecionamentos: seguir no máximo N saltos e remover `Authorization` e cabeçalhos da conexão quando o redirecionamento mudar de host. Muitos provedores redirecionam para URLs pré-assinadas (S3, Azure) que rejeitam credenciais extras. Usar `QNetworkRequest.Attribute.RedirectPolicyAttribute` com `QNetworkRequest.RedirectPolicy.UserVerifiedRedirectPolicy` e decidir no sinal `redirected`, ou tratar os saltos manualmente; definir na fase 0.
- Timeout por inatividade (sem bytes recebidos por X segundos), não por duração total, pois downloads grandes são longos.
- Herda proxy, SSL e configurações de rede do QGIS por usar `QgsNetworkAccessManager`.
- Roda na thread principal (rede assíncrona do Qt), sem bloquear a interface. Para aparecer no gerenciador de tarefas do QGIS com progresso e botão de cancelar, cada download é acompanhado por uma `QgsTask` que apenas reflete o progresso do `reply` e repassa o cancelamento.
- Manter referência ao `reply` e ao `QFile` até `finished`; depois chamar `reply.deleteLater()` e fechar o arquivo.
- Oferecer para download apenas os assets que o QGIS consideraria baixáveis, com a mesma regra de `QgsStacAsset.isDownloadable()` (excluir Zarr e TileDB). Como esse método só existe a partir do QGIS 4.0, a regra fica nos models do plugin (`models/asset.py`) e é usada nas duas versões.
- Gravar em arquivo temporário (`.part`) e renomear ao concluir com sucesso; excluir o temporário em caso de erro ou cancelamento.
- Diretório de destino escolhido pelo usuário e lembrado com `QgsSettings`; estrutura sugerida `<destino>/<coleção>/<item>/<arquivo>`.
- Verificar integridade quando o asset trouxer `file:checksum` (multihash) ou, no mínimo, comparar com `file:size`.
- Evitar downloads duplicados do mesmo asset em andamento e perguntar antes de sobrescrever arquivo existente.
- Permitir baixar vários assets de um item (seleção múltipla) e limitar a concorrência.

### 6.3. Carregamento

- A URI da camada é montada em `core/layers.py` a partir dos models do plugin, seguindo a lógica de `QgsStacAsset.uri()` e `formatName()` e acrescentando o `authcfg` da conexão. Não depender de `uri(authcfg)`, que só existe a partir do QGIS 4.0.
- Assets em nuvem compatíveis (COG, FlatGeobuf, COPC etc.) podem ser carregados sem download via `/vsicurl/`, respeitando a seção 3.4.
- Arquivos não otimizados para acesso remoto devem ser baixados antes do carregamento; o plugin deve sugerir o download nesses casos.
- O carregamento de camadas e a atualização do projeto ocorrem sempre na thread principal.

### 6.4. Erros

Tratamento de erros de conexão, autorização (401/403), indisponibilidade (404/5xx), timeout e espaço em disco insuficiente, com mensagens claras via `QgsMessageBar` e registro no log.

## 7. Arquitetura de integração com o QGIS

### 7.1. Integração STAC — QgsStacController e requisições próprias

API confirmada de `QgsStacController` (3.44):

- `fetchCollections(url)` / `fetchCollectionsAsync(url)` + `takeCollections(id)` + sinal `finishedCollectionsRequest`.
- `fetchItemCollection(url)` / `fetchItemCollectionAsync(url)` + `takeItemCollection(id)` + sinal `finishedItemCollectionRequest`.
- `fetchStacObjectAsync(url)` + sinal `finishedStacObjectRequest`. O método `takeStacObject` citado na documentação não está nos bindings Python (confirmado no 4.4.0), então não há como recuperar o objeto; não usar.
- `setAuthCfg()` / `authCfg()`.
- `cancelPendingAsyncRequests()`.
- `openLocalCatalog/Collection/Item()` para arquivos locais.

A classe não oferece pesquisa com parâmetros, filtros, POST nem paginação. Por isso:

- **Coleções:** usar `QgsStacController` (assíncrono) sempre que a conexão usar apenas `authCfg`. Se houver usuário/senha ou cabeçalhos HTTP, usar requisição própria (seção 7.2), pois o controller não os aplica.
- **Pesquisa:** o `search_service` do plugin monta a requisição `/search`:
  - GET com `collections`, `bbox`, `datetime`, `limit` e `filter` (CQL2 text), quando suficiente.
  - POST com JSON (`intersects`, CQL2 JSON ou `query`), quando necessário.
  - Paginação pelo link `next`, inclusive links com `method`/`body`.
- **Interpretação:** as respostas JSON são convertidas pelos models do plugin (seção 8), independentes dos objetos `QgsStac*`. Assim a pesquisa por GET ou POST, o controller ou a requisição própria produzem os mesmos objetos.

Validar na fase 0 se vale usar `fetchItemCollection` para pesquisas GET ou se a requisição própria é sempre preferível, por simplicidade.

### 7.2. Requisições de rede — QgsBlockingNetworkRequest

Usar `QgsBlockingNetworkRequest` dentro de `QgsTask.run()` para requisições de metadados: landing page, `/conformance`, coleções, `/search` (GET e POST) e páginas seguintes. Aplicar `authCfg` com `setAuthCfg()` e cabeçalhos conforme a seção 3.4.

Não usar para download de assets (seção 6).

Tratar:

- Erros HTTP (com leitura do corpo de erro STAC, quando houver).
- Falhas de conexão e timeout (timeout configurável).
- Respostas inválidas (JSON malformado, tipo de conteúdo inesperado).
- Problemas de autenticação e autorização.
- Cancelamento: verificar `isCanceled()` da tarefa e passar um `QgsFeedback` para a requisição.

Os objetos de rede devem ser criados dentro de `run()`, na thread da tarefa.

### 7.3. Autenticação — QgsAuthManager e QgsAuthConfigSelect

Ver seção 3.4. Toda aplicação de credenciais fica centralizada em `utils/authentication.py`, com uma única função que recebe a conexão e prepara um `QNetworkRequest`, e outra que prepara as opções do GDAL.

### 7.4. Execução assíncrona — QgsTask

Executar em segundo plano:

- Detecção de capacidades do catálogo.
- Consulta de coleções.
- Pesquisa de itens e páginas seguintes.
- Download de miniaturas e pré-visualizações.
- Preparação de Virtual Rasters.
- Acompanhamento de downloads de assets.

Cada tarefa deverá:

- Reportar progresso (`setProgress`) e permitir cancelamento.
- Capturar exceções em `run()` e devolver a mensagem em `finished()`.
- Comunicar resultados por sinais ou por `finished()`, que roda na thread principal.
- Manter apenas dados Python simples (dicionários, models) como resultado, sem widgets nem objetos do projeto.
- Ser mantida referenciada pelo plugin até terminar (evitar coleta de lixo prematura em Python).

Registrar as tarefas com `QgsApplication.taskManager().addTask()`. Não criar gerenciador de tarefas próprio.

### 7.5. Fluxo de execução

1. O usuário seleciona uma conexão STAC já cadastrada no QGIS.
2. Caso necessário, usa Nova conexão para abrir a página STAC do Gerenciador de Fontes de Dados.
3. Uma tarefa detecta as capacidades do catálogo e carrega as coleções.
4. O usuário define coleção, data, área de interesse, nuvens e limite.
5. A interface solicita uma tarefa de pesquisa, recebendo um identificador de geração.
6. A tarefa monta a requisição (GET ou POST) e executa via `QgsBlockingNetworkRequest`.
7. O JSON é convertido em models independentes da interface; filtros no cliente são aplicados, se necessários.
8. Na conclusão, a Dock descarta o resultado se o identificador de geração não for o mais recente.
9. A lista é atualizada; miniaturas são solicitadas sob demanda.
10. Downloads e VRTs são executados por tarefas próprias quando solicitados.
11. O carregamento das camadas ocorre na thread principal.

### 7.6. Regras de concorrência e segurança

- Não executar requisições bloqueantes na thread principal.
- Não acessar widgets Qt a partir de tarefas secundárias.
- Não modificar o projeto QGIS a partir de threads secundárias.
- Usar sinais e slots para comunicação entre tarefas e interface.
- Não compartilhar objetos QGIS entre threads; trafegar apenas models Python.
- Criar os objetos de rede no contexto da tarefa que os utiliza.
- Implementar cancelamento e limpeza de recursos (inclusive ao descarregar o plugin em `unload()`).
- Evitar operações redundantes para o mesmo item ou asset.
- Garantir, por identificador de geração, que uma pesquisa antiga não sobrescreva uma mais recente.
- Não registrar credenciais em logs.

## 8. Organização e arquitetura do código

Estrutura plana: a raiz do repositório é o próprio pacote do plugin. O `helper.py` instala a raiz como `emi_stac/` na pasta de plugins do QGIS (link simbólico) e empacota o zip com esse nome. Por isso todos os imports são absolutos a partir de `emi_stac` (ex.: `from emi_stac.core.search_service import SearchService`); imports relativos são proibidos pelo Ruff.

```text
<raiz do repositório>  →  pacote emi_stac
│
├── __init__.py
├── metadata.txt              # qgisMinimumVersion=3.44, qgisMaximumVersion=4.99
├── plugin.py
├── icon.svg
├── LICENSE
├── helper.py                 # install, translate, pytest, pre-commit, package, publish
├── pyproject.toml            # configuração do Ruff e do pytest
├── .pre-commit-config.yaml
├── .docker/
│   └── run-docker-tests.sh
│
├── core/
│   ├── __init__.py
│   ├── connections.py        # adaptador de leitura de QgsStacConnection
│   ├── capabilities.py       # landing page, /conformance
│   ├── collection_service.py
│   ├── search_service.py     # montagem de /search (GET/POST), filtros, paginação
│   ├── asset_service.py      # classificação e compatibilidade de assets
│   ├── download_service.py   # QgsNetworkAccessManager por blocos, fila, integridade
│   ├── rgb_composer.py       # identificação de bandas e criação de VRT
│   ├── url_signing.py        # adaptadores opcionais (ex.: Planetary Computer)
│   └── layers.py             # camada de footprints, carregamento de camadas
│
├── tasks/
│   ├── __init__.py
│   ├── base_task.py          # tratamento comum de erros, progresso, cancelamento
│   ├── capabilities_task.py
│   ├── collections_task.py
│   ├── search_task.py
│   ├── thumbnail_task.py
│   ├── vrt_task.py
│   └── download_task.py
│
├── models/
│   ├── __init__.py
│   ├── collection.py
│   ├── item.py
│   ├── asset.py
│   └── search_params.py
│
├── ui/
│   ├── __init__.py
│   ├── dock_widget.py
│   ├── search_panel.py
│   ├── results_model.py
│   ├── results_view.py
│   ├── result_delegate.py
│   ├── product_details.py
│   ├── assets_panel.py
│   └── widgets/
│       ├── __init__.py
│       └── cloud_cover_slider.py
│
├── utils/
│   ├── __init__.py
│   ├── network.py            # requisições JSON com QgsBlockingNetworkRequest
│   ├── authentication.py
│   ├── settings.py           # QgsSettings, sem credenciais
│   ├── geometry.py           # transformação para EPSG:4326, antimeridiano
│   ├── logging.py            # QgsMessageLog, mascaramento de segredos
│   └── compat.py             # diferenças Qt5/Qt6 e versões do QGIS
│
├── data/
│   └── rgb_rules.json        # mapeamento de bandas por coleção
│
├── i18n/
│   └── emiSTAC_pt_BR.ts      # nome exigido pelo helper.py (PLUGIN_DISPLAY)
│
├── icons/
│
└── tests/
    ├── fixtures/             # respostas STAC JSON reais anonimizadas
    ├── test_models.py
    ├── test_search_service.py
    ├── test_capabilities.py
    ├── test_rgb_composer.py
    ├── test_geometry.py
    └── test_connections.py
```

A estrutura poderá ser ajustada durante o desenvolvimento, desde que seja preservada a separação de responsabilidades. Arquivos de desenvolvimento (`tests/`, `helper.py`, `pyproject.toml`, `.ts`, arquivos ocultos, este plano) ficam fora do pacote publicado, conforme `PACKAGE_EXCLUDES` do `helper.py`.

### 8.1. Responsabilidades dos módulos

**models**: classes Python puras (ex.: `dataclasses`), construídas a partir do JSON STAC, sem dependência de Qt. Devem tolerar campos ausentes e versões STAC 1.0 e 1.1. São o único tipo de dado que trafega entre tarefas e interface.

**core**: regras de negócio, sem widgets. `connections.py` atua exclusivamente como adaptador de leitura de `QgsStacConnection`, sem armazenamento ou cadastro próprio.

**tasks**: subclasses de `QgsTask`, uma por responsabilidade, delegando a lógica aos serviços do `core`.

**ui**: componentes gráficos, sem regras de negócio nem chamadas de rede.

**utils**: serviços compartilhados (rede, autenticação, configurações, geometria, logging, compatibilidade).

**i18n**: arquivos de tradução.

**tests**: testes automatizados com pytest. Models, montagem de requisições, detecção de capacidades e identificação de bandas devem ser testáveis sem rede, usando as fixtures. Testes de integração com catálogos reais ficam separados e opcionais. Executar com `python helper.py pytest all`, que roda a suíte nas imagens Docker de QGIS 3.44 e 4.x.

## 9. Requisitos técnicos e boas práticas

- Python, PyQGIS e PyQt via `qgis.PyQt`, compatível com QGIS 3.44 (Qt5) e 4.x (Qt6).
- `QgsStacConnection` para ler conexões; `QgsStacController` onde sua API for suficiente (seção 7.1).
- Pesquisa STAC implementada pelo plugin sobre `QgsBlockingNetworkRequest`, executada em tarefas.
- Downloader próprio sobre `QgsNetworkAccessManager` para downloads de assets (um único caminho para todos os tipos de autenticação).
- `QgsAuthManager` para autenticação; `QgsAuthConfigSelect` apenas para seleção complementar.
- `QgsTask` e `QgsApplication.taskManager()` para operações demoradas.
- GDAL para `/vsicurl/` e VRT.
- Nenhuma dependência externa obrigatória (não usar `pystac-client`, `requests` etc.).
- Sinais e slots entre componentes; interface sempre na thread principal.
- Tratamento centralizado de erros e mensagens (`QgsMessageBar`, `QgsMessageLog`).
- Type hints em funções e métodos públicos.
- Verificar a disponibilidade de cada classe e método na versão mínima antes de usá-los.

### 9.1. Idioma e comentários

- Todo o código em inglês: nomes de módulos, classes, funções e variáveis, comentários, docstrings, mensagens de log, mensagens de exceção e textos-fonte da interface (traduzidos via `self.tr`).
- Commits e documentação técnica do repositório também em inglês. Apenas este plano e a documentação de usuário em português podem ficar em português.
- Comentários sintéticos: uma linha, explicando o porquê (decisão, limitação da API, contorno de bug), nunca o quê.
- Comentários óbvios são proibidos. Exemplos a evitar: `# create layer`, `# loop over items`, `# return result`, cabeçalhos numerados como `# 1) Required files`.
- Docstrings curtas, de uma linha, apenas em módulos, classes e funções públicas cujo propósito não seja evidente pelo nome. Parâmetros só são documentados quando o tipo e o nome não bastam.
- Não deixar código comentado nem `TODO` sem referência a uma issue.
- Cabeçalho de licença padrão em cada arquivo `.py`, curto (nome do plugin, copyright, GPL-2.0-or-later), seguindo o modelo do `helper.py`.

### 9.2. Ferramentas de desenvolvimento

Arquivos adaptados a partir dos modelos fornecidos e já validados com `pre-commit run --all-files` (Ruff 0.15.8):

**`.pre-commit-config.yaml`**

- Mantidos os hooks de `pre-commit-hooks` v6.0.0; acrescentados `check-json` (fixtures STAC) e `mixed-line-ending --fix=lf`.
- Ruff como único linter, formatador e ordenador de imports (`ruff-check --fix` e `ruff-format`), no repositório atual `astral-sh/ruff-pre-commit`.
- Removidos `black` e `isort`: duplicavam o Ruff e conflitavam com ele (o modelo usava 88 colunas no `ruff-format` e 120 no `ruff_defaults.toml`).
- Argumentos de linha de comando removidos dos hooks; toda a configuração fica no `pyproject.toml`, que também vale para o editor e para o Ruff executado manualmente.
- Removida do `exclude` a referência ao template cookiecutter.

**`pyproject.toml` (a partir de `ruff_defaults.toml`)**

- `line-length = 88` e `target-version = "py310"`, valores únicos para lint e formatação.
- Mesma seleção de regras do modelo, com estes ajustes exigidos pelo Ruff 0.15: removidas `E999`, `S320`, `UP027` e `UP038` (descontinuadas, impediam o Ruff de rodar); regras remapeadas pelos novos códigos (`TCH*` → `TC*`, `PGH001` → `S307`, `PGH002` → `G010`, `PLR1701` → `SIM101`, `RUF011` → `B035`, `TRY200` → `B904`, `TRY302` → `TRY203`).
- `ignore = ["N802", "N815"]`, porque a API do Qt/QGIS exige nomes camelCase (`initGui`, `closeEvent`, sinais).
- `helper.py` isento de `T201`, `S603` e `S607` (usa `print` e `subprocess` de propósito).
- Mantidos `ban-relative-imports = "all"`, as exceções de `tests/` e as opções de pytest-style; `known-first-party = ["emi_stac"]`.

**`helper.py`**

- `PLUGIN_NAME = "emi_stac"`, `PLUGIN_DISPLAY = "emiSTAC"`, `QGIS_MINIMUM_VERSION = "release-3_44"`.
- Corrigido `PACKAGE_EXCLUDES`: excluía `test`, mas a pasta é `tests`; acrescentados `pyproject.toml`, `plano*` (este plano) e `*.ts`.
- `translate` passa a funcionar com `pylupdate6` (Qt6, CLI diferente) ou `pylupdate5`, e procura `lrelease` com os nomes usados pelas distribuições Qt5/Qt6.
- `qgisMaximumVersion` incluído nas chaves obrigatórias do `metadata.txt`, para garantir que o plugin seja oferecido no QGIS 4.
- Removidos comentários óbvios e a constante não usada `CONTAINER_PLUGIN_PATH`; código ajustado às regras do Ruff.
- Criado `.docker/run-docker-tests.sh`, chamado por `helper.py pytest`, que monta o plugin como `emi_stac` dentro do contêiner e roda o pytest com `QT_QPA_PLATFORM=offscreen`.

Comandos:

- `python helper.py install [3|4]`: instala por link simbólico no perfil do QGIS 3 ou 4.
- `python helper.py translate [pt_BR]`: atualiza o `.ts` e compila o `.qm`.
- `python helper.py pytest all`: testes em QGIS 3.44 e 4.x.
- `python helper.py pre-commit all`: lint e formatação.
- `python helper.py package`: valida o `metadata.txt` e gera `build/emi_stac-<versão>.zip`.

Instalar os hooks uma vez com `pre-commit install`. Nenhum commit entra no repositório sem passar pelos hooks.

### 9.3. Compatibilidade Qt 5.15 / Qt6 (QGIS 3.44 e 4.x)

O plugin tem um único código-fonte, sem ramificações por versão, usando somente APIs presentes em Qt 5.15 e Qt6 e em QGIS 3.44 e 4.x.

**Imports**

- Importar Qt exclusivamente de `qgis.PyQt` (`from qgis.PyQt.QtCore import Qt`). Nunca importar `PyQt5` ou `PyQt6` diretamente.
- `sip` via `from qgis.PyQt import sip`.
- Classes que mudaram de módulo entre Qt5 e Qt6 (`QAction`, `QActionGroup`, `QShortcut`: `QtWidgets` → `QtGui`) são importadas em um único lugar, `utils/compat.py`, e o resto do código importa de lá.

**Enums**

- Sempre na forma com escopo completo, aceita por PyQt5 5.15 e obrigatória no PyQt6:
  - Qt: `Qt.AlignmentFlag.AlignLeft`, `Qt.ItemDataRole.UserRole`, `Qt.CursorShape.WaitCursor`, `Qt.CheckState.Checked`, `Qt.Orientation.Horizontal`, `Qt.DockWidgetArea.RightDockWidgetArea`, `Qt.MouseButton.MiddleButton`.
  - Widgets: `QDialogButtonBox.StandardButton.Ok`, `QSizePolicy.Policy.Expanding`, `QAbstractItemView.SelectionMode.SingleSelection`, `QMessageBox.StandardButton.Yes`.
  - Rede: `QNetworkRequest.Attribute.HttpStatusCodeAttribute`, `QNetworkReply.NetworkError.NoError`.
  - QGIS: `Qgis.MessageLevel.Warning`, `Qgis.GeometryType.Polygon`, `Qgis.LayerType.Raster`, `QgsTask.Flag.CanCancel`. Não usar enums antigos sem escopo (`Qgis.Warning`, `QgsMapLayer.RasterLayer`, `QgsWkbTypes.PolygonGeometry`), removidos no QGIS 4.
- Não passar inteiros no lugar de enums nem comparar enums com inteiros; o PyQt6 não converte automaticamente. Para combinar flags, usar `|` entre membros do enum.

**Funções e classes**

- `exec()` em vez de `exec_()` (diálogos, menus, `QEventLoop`).
- `QRegularExpression` em vez de `QRegExp` (removido no Qt6).
- `QFontMetrics.horizontalAdvance()` em vez de `width()`.
- `QScreen` / `QGuiApplication.primaryScreen()` em vez de `QDesktopWidget`.
- Tipos de campo com `QMetaType.Type` (ex.: `QgsField("cloud", QMetaType.Type.Double)`), disponível desde QGIS 3.38, em vez de `QVariant.Type`. Não usar `QVariant` como contêiner de valores; usar tipos Python.
- Posição de eventos de mouse centralizada em `utils/compat.py` (o Qt6 prefere `position()`, ausente no Qt 5.15). Em ferramentas de mapa, usar `QgsMapMouseEvent.mapPoint()`, igual nas duas versões.
- Não usar `QtWebKit`. Miniaturas apenas com `QPixmap`/`QImage`; verificar formatos com `QImageReader.supportedImageFormats()`, pois o Qt6 do QGIS pode não ler webp.
- Strings traduzíveis sem f-string dentro de `self.tr()`: `self.tr("{n} items found").format(n=count)`.
- Nenhuma API do QGIS marcada como obsoleta na 3.44 deve ser usada, pois pode ter sido removida no QGIS 4.

**Verificação**

- Testes em QGIS 3.44 (Qt5) e 4.x (Qt6) com `python helper.py pytest all`; nenhuma funcionalidade é considerada pronta sem passar nas duas.
- Rodar o script oficial `pyqt5_to_pyqt6.py` do QGIS (o mesmo usado pelo plugins.qgis.org) apenas como relatório antes de cada versão; qualquer achado bloqueia a publicação.
- A revisão de código verifica enums sem escopo e imports diretos de `PyQt5`/`PyQt6`.

## 10. Resultado esperado

Plugin funcional, instalável no QGIS, denominado **emiSTAC**, com interface integrada por Dock Widget e capacidade de:

1. Utilizar conexões STAC previamente cadastradas no QGIS, inclusive suas credenciais.
2. Abrir a interface nativa do QGIS para cadastrar novas conexões.
3. Atualizar a lista de conexões disponíveis.
4. Detectar as capacidades do catálogo e adaptar os filtros disponíveis.
5. Selecionar coleções.
6. Pesquisar imagens por data ou intervalo temporal.
7. Definir a área de interesse pela extensão do mapa, de camadas, de feições selecionadas ou de retângulo desenhado.
8. Filtrar resultados por cobertura máxima de nuvens (no servidor ou no cliente).
9. Paginar resultados.
10. Apresentar resultados com miniaturas e metadados.
11. Exibir a área de abrangência das imagens no mapa.
12. Carregar imagens em cor natural (asset visual ou VRT).
13. Consultar os metadados e a relação completa de assets.
14. Baixar assets com progresso, cancelamento e verificação de integridade.
15. Carregar recursos compatíveis diretamente no projeto.
16. Executar pesquisas e downloads sem congelar a interface.
17. Funcionar em QGIS 3.44 e 4.x.
18. Disponibilizar interface em inglês e português.
19. Código em inglês, aprovado pelos hooks de pre-commit e testado em QGIS 3.44 e 4.x.

## 11. Ordem de implementação

### Fase 0 — Prova de conceito (1 a 2 dias, no console Python do QGIS)

Validar, contra ao menos três catálogos reais (ex.: Earth Search/Element 84, Microsoft Planetary Computer e um catálogo com autenticação):

1. Leitura de conexões com `QgsStacConnection` e campos de `Data`.
2. `iface.openDataSourceManagerPage("stac")` em 3.44 e 4.x (chave já conferida no código-fonte; confirmar o comportamento na interface).
3. Pesquisa GET e POST com `QgsBlockingNetworkRequest` dentro de uma `QgsTask`, com `authCfg` e cabeçalhos.
4. Suporte a CQL2 e `intersects` nos catálogos testados.
5. Downloader próprio sobre `QgsNetworkAccessManager` com um asset grande (uso de memória, progresso, cancelamento, timeout por inatividade), nas três formas de autenticação (`authCfg`, usuário/senha, cabeçalhos) e com redirecionamento para URL pré-assinada, em QGIS 3.44 e 4.x.
6. Abertura de COG via `/vsicurl/` com e sem autenticação, e criação de VRT RGB.
7. Comportamento em QGIS 3.44 e 4.x.
8. Tags das imagens Docker `qgis/qgis` para 3.44 e 4.x usadas pelo `helper.py`, e caminho do perfil do QGIS 4 usado por `helper.py install 4`.

Registrar os resultados e ajustar este plano antes da fase 1.

### Fases seguintes

1. Ferramentas e esqueleto: `pyproject.toml`, `.pre-commit-config.yaml`, `helper.py`, `.docker/`, `LICENSE`, `metadata.txt` (3.44 a 4.99), Dock, botão, i18n, logging e compatibilidade Qt5/Qt6; validar `helper.py install`, `pre-commit all`, `pytest all` e `package` antes de seguir.
2. Models e fixtures, com testes unitários.
3. Conexões, autenticação e detecção de capacidades.
4. Coleções e pesquisa básica (bbox, data, limite, paginação), com cancelamento e descarte de resultados obsoletos.
5. Lista de resultados com miniaturas sob demanda e camada de footprints.
6. Tela de detalhes e relação de assets.
7. Download e carregamento direto de assets.
8. Cor natural (asset visual e VRT).
9. Filtros avançados: nuvens (CQL2/Query/cliente), geometria de feição (POST/cliente), retângulo desenhado.
10. Adaptadores de assinatura de URL (Planetary Computer) e casos `s3://`.
11. Traduções, documentação de usuário, empacotamento e publicação.

**Princípio fundamental do desenvolvimento:** o emiSTAC deve ser uma extensão integrada ao ecossistema do QGIS, reutilizando suas conexões, autenticação, mecanismos de rede, gerenciamento de tarefas e recursos de visualização, implementando apenas o que a API nativa não oferece e sem criar estruturas paralelas desnecessárias.

O resultado deverá ser um plugin consistente com os padrões de desenvolvimento do QGIS, com código organizado, documentado, testável e preparado para evolução futura.
