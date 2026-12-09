# Pós-produção e controle de qualidade

## Estúdio Belletti

| Caminho | Capacidade útil |
| --- | --- |
| Estúdio nativo | Importar imagens e mídias compatíveis, ordenar e aparar cenas, reenquadrar, posicionar títulos e legendas, importar SRT, colocar áudios em faixas, ajustar volume e fades, exportar MP4 vertical |
| Animações nativas | Texto com `pop`, `slide`, `fade` ou `none`; plano com zoom simples; estilos `impact`, `editorial`, `plain` e `karaoke` |
| Combeiro nativo | O modelo do quadro inclui superfícies translúcidas em camadas de texto. Para aplicar placas em outros projetos, use composição ou elementos preparados. |
| Preparar a mídia e finalizar no Estúdio | Gradação HLG para SDR por tomada, rastreamento, recorte com máscara, speed ramp, reflexo localizado ou recorte em profundidade |
| Fonte personalizada e efeitos compostos | Aplicar numa etapa externa apropriada e importar composição ou plano tratado. Preserve uma alternativa editável quando a ferramenta der suporte. |

O exportador atual consultado renderiza 1080 × 1920, 30 fps e H.264. O limite do projeto é 120 segundos. Os presets são parâmetros para configurar camadas, sem migração de projetos e sem pressupor um botão de importação. Para outro formato, confirme a rota de renderização e verifique o arquivo resultante.

## Ordem de trabalho

1. **Ingestão.** Leia codec, transferência, faixa, taxa, matriz de rotação, duração e presença de áudio. Respeite a rotação gravada. Mantenha os originais e exporte derivados. Se a fonte HEVC/HDR não abrir no navegador, prepare um derivado H.264 compatível.
2. **Montagem.** Faça seleção, corte bruto, cortes por ação, reenquadramento vertical e definição da hora de leitura. Evite cortar nomes de cartas, dedos que executam a ação e informações essenciais do pacote.
3. **Cor.** Uniformize primeiro as correções técnicas e depois a estética. Diferencie HLG, PQ, SDR e perfis log. No HLG, use gerenciamento de cor para o SDR, observe brancos das caixas e sombras, escolha intensidade e roll-off por tomada e confira metadados. Compare plano a plano nos monitores de referência e num telefone. Um pixel saturado na gravação pode perder textura, situação em que outra tomada pode ser melhor.
4. **Movimento.** Use antecipação pequena, aceleração, chegada e pausa. Um corte seco pode ganhar força se o próximo plano continua a mesma direção. Para produto, estabilize detalhes e deixe o espectador ler. Evite deslocamentos bruscos repetidos e flashes intensos.
5. **Tipografia.** Posicione em área de conteúdo visível, confira contraste no pior quadro, quebras por unidade de sentido, acentos e leitura. Use um nível de impacto e um de apoio. Reserve a região inferior e a coluna direita para a interface. Se houver patrocinador ou outra exigência, use o posicionamento autorizado sem disputar o foco.
6. **Som.** Limpe ruído moderadamente e evite voz metálica. Equalize e comprima com critério, atenue trilha durante frases, mantenha ambientes curtos e use efeitos em ações reconhecíveis. Faça prévia em alto-falante de celular e fone. Como ponto de partida editorial em Reels com fala, avalie algo na faixa de −16 a −14 LUFS integrados e pico verdadeiro de até −1 dBTP. Adapte à peça e à entrega.
7. **Exportação.** Reproduza o resultado completo. Confira começo imediato, sincronismo, volume, legibilidade sem som, ação final, arquivo íntegro e formato. Observe os primeiro e último quadros, faça uma amostra em cortes-chave e confirme que a exportação reflete o mesmo enquadramento da prévia. Revise direitos dos recursos para o uso solicitado.

## Achado → ação

| Achado | Ação de edição |
| --- | --- |
| Brancos recortados e sem relevo | Trate as altas luzes e escolha outro trecho se o detalhe já se perdeu na captura |
| Planos alternam muito claro e escuro | Corrija por plano, compare regiões equivalentes e reveja a profundidade da vinheta |
| Produto some sob título ou legenda | Mova o texto ou reenquadre, use placa curta e confira o pior quadro |
| A trilha disputa palavras ou consoantes | Abaixe a faixa durante as frases, redistribua os acentos sonoros e teste no celular |
| Animação roubou a leitura | Reduza amplitude ou atraso de entrada e aumente o tempo estável |
| Corte seco parece acidental | Alinhe direção, escala ou posição do objeto, ou conecte com a continuidade da narração |
| Pronúncia ou regra de jogo incerta | Valide o termo e o texto da carta por fonte confiável e revise a frase em contexto |

A auditoria técnica é uma triagem, complementada pela revisão visual e auditiva. Exemplo de uso na pasta da skill.

```bash
python scripts/auditar_reel.py /caminho/video.mp4
```

## Revisão criativa

- **Primeiro quadro.** Identifique assunto e interesse numa captura reduzida. Se a primeira imagem só oferece uma vinheta, abra no produto ou na ação.
- **Promessa e prova.** O vídeo responde à pergunta que abre? Existe imagem suficiente para confirmar o que a voz afirma?
- **Clareza sem som.** Acompanhe a peça inteira apenas visualmente e procure as quebras de sentido, títulos cortados e CTA encoberto.
- **Clareza com som.** Escute a fala em celular, sem conferir a legenda, e marque nomes, pausas e trechos em que a música disputa as palavras.
- **Olhar de colecionador.** Confira a carta, variante, estado, mana, arte ou embalagem que a pessoa precisa reconhecer. Valide se os recortes ajudam a entender a peça.
- **Coerência da edição.** Compare quadro equivalente entre versões e procure melhora mensurável ou visível em cor, leitura, estabilidade e ritmo. Preserve o que foi aprovado.
- **Entrega.** Confira o arquivo e a ação final. Priorize erros de fato e falhas de leitura antes de ajustes cosméticos. Refaça a exportação após alterar algo que afeta a peça.
