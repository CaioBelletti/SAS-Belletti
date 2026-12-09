# Métricas e testes criativos

## Conexão

Use o conector Metricool para verificar as marcas e confirmar o perfil do Instagram autorizado. A conta do Instagram precisa ser profissional para acessar os insights. Se faltar conexão, use o endereço da marca informado pelo conector. Na página de conexões, selecione Instagram e autorize a conta oficial da Belletti no próprio Instagram. Refaça a consulta de marcas após a autorização e confirme o perfil retornado antes de ler métricas. [Ajuda do Metricool para conectar o Instagram](https://help.metricool.com/how-to-connect-instagram-to-metricool-sermi)

## Leitura

1. Use `getanalyticsavailablemetrics` com `network=instagram` e `connector=reels` para confirmar os campos vigentes. Consulte `getanalyticsdatabymetrics` com o `brandId` confirmado, intervalo ISO com fuso de São Paulo e só os campos necessários. Preserve a URL ou ID do Reel para identificar cada linha.
2. Leia alcance orgânico, visualizações, tempo médio assistido e retenção quando disponíveis. Leia compartilhamentos e salvamentos quando o objetivo for descoberta ou interesse. Para contato comercial, acompanhe conversas qualificadas em uma fonte autorizada capaz de relacioná-las ao conteúdo.
3. Use janelas equivalentes, como primeiras 24 horas ou primeiros sete dias, quando os dados permitirem recuperar esse ponto de observação. Registre data da coleta e idade do conteúdo. Compare Reels com objetivo e duração parecidos. Apresente separadamente os resultados de mídia paga quando existirem.
4. Informe a fonte, período, dados faltantes e limitações. Mantenha os nulos como indisponíveis. Visualização é reprodução e alcance é conta atingida. O tempo médio dividido pela duração do vídeo pode ser uma razão aproximada, com influência de repetições, se as definições forem compatíveis. Use a retenção nativa quando ela estiver disponível. Evite atribuir mensagens ou vendas ao Reel quando a origem não puder ser comprovada.

## Campos verificados no conector de Reels

| Campo | Referência de dezembro de 2026 |
| --- | --- |
| Data, ID e link | `IGRE02`, `IGRE04`, `IGRE06` |
| Alcance e visualizações orgânicas | `IGRE11`, `IGRE23` |
| Salvamentos e compartilhamentos orgânicos | `IGRE12`, `IGRE21` |
| Tempo médio, retenção e taxa após três segundos | `IGRE24`, `IGRE27`, `IGRE28` |

## Devolutiva

Apresente a conta, a janela, o desempenho por vídeo e a comparação com peças semelhantes. Selecione uma hipótese verificável para o próximo conteúdo. Quando a abertura perde público cedo e o dado de retenção confirma isso, teste revelar o close de maior interesse antes. Quando o alcance é bom e há poucos contatos com origem conhecida, teste um CTA mais específico. Mude um elemento principal por vez e anote o que foi alterado.

Informe os horários como sugestões quando o usuário pedir. Configure relatórios agendados somente quando o usuário solicitar uma frequência. Use dados disponíveis sob a conexão e o plano da marca. [Limites e requisitos do Metricool](https://help.metricool.com/mcp-limits-and-plan-requirements-h72jg)

## Comparações que ajudam a edição

- Para descoberta, compare alcance e compartilhamentos por mil contas alcançadas no mesmo Reel, quando o alcance for positivo. Para utilidade, use salvamentos por mil contas alcançadas, com a mesma definição e período. Some interações para relatórios quando fizer sentido e trate a soma do alcance por vídeo como exposições por peça, pois a mesma conta pode aparecer em vários Reels.
- Para identificar onde editar, use retenção, tempo médio e taxa após três segundos quando disponíveis. Compare também duração e curva por trecho. Uma média pode permanecer estável apesar de uma mudança importante no início ou no final.
- Em um teste de compra de coleções, mantenha corpo e CTA equivalentes e compare uma primeira imagem baseada em produto com uma baseada em pergunta. Para conteúdo educativo, teste resultado primeiro contra cartas primeiro e observe retenção e salvamentos.
- Guarde um registro com Reel, data, formato, duração, gancho, CTA, condição do teste, dados e próximo passo. Quando faltar ponto comparável, deixe a conclusão em aberto.
