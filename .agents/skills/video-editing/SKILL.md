---
name: video-editing
description: Monte, edite e confira Reels produzidos com arquivos locais no Estúdio Belletti. Use para escolher tomadas, ajustar cortes e reenquadramento, sincronizar fala, legendas, música e efeitos, ou revisar um MP4.
license: MIT
metadata:
  origin: ECC v2.2.3, adaptado ao Belletti SAS
---

# Montagem e acabamento de Reels

1. Revise a mídia, a fala ou a transcrição. Marque o gancho, o momento de prova, a virada e o desfecho. Mantenha as pausas que ajudam a entender a história. Para aplicar uma estética medida, combine [taste-distillation](../taste-distillation/SKILL.md) com [taste-application](../taste-application/SKILL.md).
2. Monte no Estúdio Belletti. Importe a base visual ou os planos tratados, com a voz, as legendas e os efeitos em trilhas editáveis. Em uma revisão visual, mantenha a voz aprovada e confira os pontos de entrada e saída antes de mover cenas.
3. Aplique títulos e marca no estilo da Belletti e confira a leitura com a interface do Instagram sobreposta. Use cor, animação e som nos momentos em que ajudam a explicar ou dar impacto.
4. Salve uma versão editável. Exporte no formato solicitado, assista ao MP4 com som, confira trechos críticos sem som e valide a duração, a resolução, a taxa de quadros e a presença de áudio com `ffprobe`.

```sh
ffprobe -v error -show_entries stream=codec_name,codec_type,width,height,r_frame_rate \
  -show_entries format=duration -of json media/ecc-video/combeiro-final-v1.mp4
```

Confira a pronúncia de nomes das cartas, a continuidade de voz e música, o contraste das legendas e o primeiro e último quadros. Se a locução e as legendas já estiverem prontas, ajuste os cortes ao que foi aprovado. Use versões distintas para o projeto e os arquivos exportados.

Fonte [Video Editing do ECC](https://github.com/affaan-m/ECC/blob/c05b2d6614f62f6db0047669aa4eefb223d478f9/skills/video-editing/SKILL.md).
