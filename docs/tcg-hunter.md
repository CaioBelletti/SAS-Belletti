# Belletti TCG Hunter

O módulo do SAS Belletti acompanha impressões de cartas e produtos lacrados em `/tcg-hunter/`. A navegação usa o login do SAS. Um superusuário pode conceder a permissão `tcg_hunter.view_item` e, conforme a função, as permissões de inclusão/edição de itens, inclusão de cotações, inclusão/edição de perfis e `run_sync`. Associar um SKU do catálogo cria um link para a sua ficha.

## Coleta e rastreabilidade

- A Card Kingdom publica catálogos separados para [singles](https://api.cardkingdom.com/api/v2/pricelist) e [lacrados](https://api.cardkingdom.com/api/sealed_pricelist). O módulo importa preços com disponibilidade identificada, usando o UUID da impressão e o acabamento/estado nas singles e o ID do produto lacrado nos selados. O preço acompanha o link e a data da publicação. Os singles reconhecem inglês e as condições Near Mint, Excellent, Very Good e Good.
- [Scryfall](https://scryfall.com/docs/api/cards) fornece preços de referência de singles por impressão, acabamento e moeda. [TCGCSV](https://tcgcsv.com/docs) fornece preços de referência por categoria, grupo e produto TCGplayer. Preços de referência aparecem no histórico e no painel.
- O [Banco Central do Brasil](https://dadosabertos.bcb.gov.br/dataset/taxas-de-cambio-todos-os-boletins-diarios) fornece a PTAX de venda de fechamento para USD, EUR e JPY em BRL por unidade de moeda. A análise usa boletins de até sete dias, cobrindo fins de semana e feriados.
- A [LigaMagic](https://www.ligamagic.com.br/) é registrada por observação ou importação CSV. Identifique a mesma edição, número, idioma, acabamento, condição e conteúdo da unidade ou embalagem, e confirme o estoque. Use o link da oferta ou do produto na LigaMagic e a hora da consulta. A consulta automatizada direta devolveu HTTP 403, e o responsável confirmou a ausência de integração oficial com ERPs.
- Ofertas internacionais externas podem ser registradas com link, estoque conferido, horário, moeda e frete até o redirecionador ou remetente. Para um feed HTTPS próprio ou autorizado no formato abaixo, configure as variáveis específicas. O feed de LigaMagic é reservado a um CSV da equipe ou outra fonte expressamente autorizada.

## Uso e cálculo

1. Abra **Monitorar item** e selecione o tipo. Informe a variante exata e os identificadores das fontes disponíveis. Para Scryfall, use o código da edição e idioma da impressão. Para TCGCSV, informe o nome exato no site se houver diferença na nomenclatura.
2. Registre uma cotação da LigaMagic e, se aplicável, outra oferta internacional em **Registrar cotação** ou **Importar cotações**.
3. Em **Logística**, informe um orçamento válido por unidade. Use USD para [USCloser](https://www.uscloser.com/pt/terms-and-policies) e JPY para [ZenMarket](https://zenmarket.jp/pt/fees.aspx). Confirme frete internacional, seguro, serviço, custos adicionais, spread, taxas e despesas de revenda. Para usar uma oferta Card Kingdom no ranking, vincule uma rota USCloser e informe o frete da loja até o endereço nos EUA, inclusive quando ele for zero.
4. Vincule a rota ao item. Entre ofertas de revenda comparáveis, a base é o menor preço anunciado disponível na LigaMagic. O ranking ordena pelo lucro estimado de cada item com impostos e inclui itens que atingem a meta de margem e lucro. Uma oferta entra nesse cálculo por até 48 horas após a observação ou publicação. A ausência do anúncio no catálogo Card Kingdom posterior ou a retirada explícita encerra sua disponibilidade.
5. O ranking usa o cenário com impostos. O simulador também calcula o cenário hipotético de imunidade a partir da alíquota de ICMS informada para esse cenário. O modelo usa II percentual, ICMS por dentro, custo unitário completo e taxas de revenda. O lucro é a receita líquida menos o custo total. A margem usa como denominador o preço bruto de revenda. O teto corresponde ao último valor unitário que cumpre as duas metas após arredondamentos. Para uma operação real, confirme enquadramento, alíquotas e outros tributos incidentes antes de avaliar um desembaraço. [Receita Federal — tributação de remessas](https://www.gov.br/receitafederal/pt-br/assuntos/aduana-e-comercio-exterior/manuais/remessas-postal-e-expressa/topicos/tributacao) · [TRF3 — decisão sobre cards Magic](https://web.trf3.jus.br/acordaos/Acordao/BuscarDocumentoPje/380861547).
6. Um alerta interno é criado na entrada do item na meta. Ao deixar a meta ou perder uma evidência válida ele é encerrado. O histórico conserva os valores e links do momento em que o alerta foi gerado.

Os preços brasileiros são anúncios. A projeção depende dos custos informados e da disponibilidade da oferta. Quando um item está abaixo da meta ou carece de evidência, o painel mostra a causa.

## CSV de evidências

Baixe o cabeçalho em **Importar cotações**. Use UTF‑8 separado por vírgula, até 1.000 linhas e 512 kB. A coluna `item` usa o código de monitoramento. `variante` usa o texto integral mostrado na ficha. `preco` e `frete` usam ponto decimal. Para uma oferta internacional, preencha o frete na moeda da oferta, com zero se grátis. `observado_em` usa ISO 8601 com fuso. `tipo` é `offer` ou `reference`. `disponivel` recebe `1` para disponibilidade ou `0` para retirada. Uma retirada usa o mesmo link e um horário posterior. Cotações repetidas com os mesmos dados são idempotentes. Um lote com linhas inválidas é recusado integralmente.

## Homologação e operação

A branch parte da revisão utilizada pelo ambiente `homologacao` do SAS Belletti. Use o PostgreSQL desse ambiente. Rode `migrate` e `collectstatic` antes de ativar o módulo. A ativação usa `TCG_HUNTER_ENABLED=True`. Para o monitor periódico no mesmo serviço web, defina `TCG_HUNTER_SCHEDULER=True` e acrescente `--config python:tcg_hunter.gunicorn` à inicialização do Gunicorn. Um lock PostgreSQL impede ciclos concorrentes entre workers. O ciclo verifica a agenda a cada cinco minutos, com preços de mercado diários e PTAX a cada seis horas. Feeds autorizados são verificados aproximadamente a cada hora.

`python manage.py seed_tcg_hunter_pilot` cadastra idempotentemente Sol Ring CMD #261 e Foundations Play Booster Pack em homologação. Os cadastros usam identificadores reais. As cotações só são gravadas após a leitura das fontes. A coleta pode ser executada manualmente com `python manage.py sync_tcg_hunter`.

Para habilitar feeds próprios, configure `TCG_HUNTER_LIGA_FEED_URL` ou `TCG_HUNTER_OFFERS_FEED_URL`. Proteja tokens opcionais nas variáveis `TCG_HUNTER_LIGA_FEED_TOKEN` e `TCG_HUNTER_OFFERS_FEED_TOKEN`. Os endereços devem entregar CSV HTTPS no formato acima e não podem apontar para o site público da LigaMagic.

Para desativar a funcionalidade, remova o agendamento e defina as duas opções de ativação como `False`. O código da branch anterior continua compatível com as tabelas novas, que preservam o histórico.
