# emiSTAC — resultados da fase 0

Verificado em contêineres Docker `qgis/qgis:3.44` (QGIS 3.44.16, Qt 5.15, PyQt 5.15.11) e `qgis/qgis:latest` (QGIS 4.5.0-Master, Qt 6.10, PyQt 6.10.2), em 15/12/2026.

## Confirmado

- `QgsStacConnection.Data` tem `url`, `authCfg`, `username`, `password` e `httpHeaders` nas duas versões; `httpHeaders.headers()` devolve um `dict`.
- `QgisInterface.openDataSourceManagerPage` existe nas duas versões (o comportamento na interface ainda precisa ser conferido manualmente).
- `QgsAuthManager.updateNetworkRequest(request, authcfg)` no PyQGIS **devolve `(bool, QNetworkRequest)`** e não altera o argumento; é preciso usar a cópia devolvida. `QgsHttpHeaders.updateNetworkRequest(request)` altera o próprio request.
- O Qt6 grava os nomes de cabeçalho em minúsculas (`x-key`); comparações devem ignorar maiúsculas.
- `QgsBlockingNetworkRequest.get/post` e `ErrorCode.NoError` iguais nas duas versões.
- `Qgis.RasterRangeLimit`, `Qgis.TransformDirection`, `QgsTask.Flag.CanCancel`, `QgsCodeEditorJson` e `transformBoundingBox(..., handle180Crossover)` disponíveis nas duas versões.
- `QgsStacAsset.isDownloadable()` só existe no 4.x (confirmado); a regra fica em `models/asset.py`.
- `QgsStacCollection` não expõe `item_assets` nem o JSON original. Por isso as coleções também são lidas por requisição própria (um único caminho), e não pelo `QgsStacController`, que só seria útil com `authCfg`.
- Downloader próprio (`core/download_service.py`) testado nas duas versões contra servidor HTTP local: gravação por blocos em `.part`, progresso, cancelamento, timeout por inatividade, verificação de `file:checksum` (multihash) e tamanho, erro 401/404, e redirecionamento manual (`ManualRedirectPolicy`) que remove `Authorization` e cabeçalhos ao mudar de host.
- Imagens Docker: a tag `release-3_44` não existe; o `helper.py` passa a usar `3.44`. A tag `latest` hoje é a 4.5 de desenvolvimento.

## Pendente (exige rede e QGIS com interface)

O ambiente de desenvolvimento não alcança os catálogos. Rodar no console Python do QGIS 3.44 e 4.x:

```python
exec(open("/home/alexandre/Qgis/Git/EmiStac/tests/integration/check_catalogs.py").read())
```

O script testa Copernicus Data Space, Earth Search, INPE BDC e Planetary Computer: capacidades, coleções, pesquisa GET/POST, CQL2, `intersects`, paginação e a chave de miniatura escolhida. Também falta conferir:

- `iface.openDataSourceManagerPage("stac")` abrindo a página STAC;
- abertura de COG por `/vsicurl/` com e sem credenciais (via `GDAL_HTTP_HEADERS` por prefixo de host com `gdal.SetPathSpecificOption`);
- caminho do perfil do QGIS 4 usado por `helper.py install 4`.

## Desvios em relação ao plano

- Miniaturas: carregadas por `QgsNetworkAccessManager` assíncrono na thread principal (`core/thumbnail_loader.py`), sem uma `QgsTask` por miniatura, para não encher o gerenciador de tarefas com dezenas de entradas.
- Capacidades e coleções numa única tarefa (`tasks/capabilities_task.py`).
- Novo `core/session.py`, que concentra conexão, capacidades, coleções e a geração das pesquisas, para a interface ficar sem regra de negócio.
- Fixtures em `tests/fixtures` seguem a estrutura real de cada provedor, mas foram escritas à mão (sem acesso à rede); trocar por respostas reais anonimizadas quando possível.

## Interface (layout da Norma, dez/2026)

- Dock com duas páginas (`QStackedWidget`): busca com cards de resultado e detalhes do item, seguindo `dock_search.ui`, `dock_details.ui` e `item_imagem.ui`, com widgets padrão do QGIS e ícones SVG próprios em `icons/`.
- Cards desenhados por delegate (`ui/result_delegate.py`), sem botões com relevo: os ícones olho (cor natural no mapa) e seta (download) respondem ao clique. Duplo clique abre os detalhes.
- Mantidos fora do layout original, por exigência do plano: controle de nuvens (linha compacta abaixo do período) e as opções "Feições selecionadas" e "Qualquer lugar" na área de interesse. O limite por página fica nas configurações (`emiSTAC/search/limit`, padrão 50).
- Composições (cor natural, falsa cor, SWIR, agricultura) e índices (NDVI, NDWI, NDMI, NBR, NDBI) são montados como VRT a partir de `eo:common_name`; índices usam a função de pixel `norm_diff` do GDAL.
- `self.tr()` do PyQt não encontra as traduções em subclasses Python; as classes de interface usam `TranslatableMixin` (`utils/i18n.py`), com a mesma chave de contexto que o `pylupdate` extrai.
