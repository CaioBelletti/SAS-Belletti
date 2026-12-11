---
name: taste-application
description: Aplique um perfil visual medido a planos locais e monte um primeiro corte para o Estúdio Belletti. Use para aplicar cor, cadência e efeitos de referência a material filmado ou renderizado pela loja.
license: MIT
metadata:
  origin: ECC v2.2.3, adaptado ao Belletti SAS
---

# Aplicar o perfil aos planos da Belletti

1. Use o perfil da skill [taste-distillation](../taste-distillation/SKILL.md). Prepare os planos locais que podem ser recortados e trate a duração solicitada como alvo de montagem.
2. Rode o comando a partir da raiz do SAS. O exemplo exporta uma base visual em 9:16, com a cor aplicada e a cadência da referência.

```sh
python scripts/ecc_video/forge.py --genre combeiro-3d-v1 \
  --root media/ecc-video/perfis --takes media/plano-a.mp4 media/plano-b.mp4 \
  --width 1080 --height 1920 --fps 30 --duration 20 --strength 0.65 \
  --work media/ecc-video/planos --out media/ecc-video/combeiro-base-v1.mp4
```

3. Rode a verificação. Use o resultado para localizar desvios de cor, contraste, ritmo ou banding. Decida pelo vídeo também, especialmente em pele, áreas escuras e texto.

```sh
python scripts/ecc_video/verify.py media/ecc-video/combeiro-base-v1.mp4 \
  --genre combeiro-3d-v1 --root media/ecc-video/perfis --source media/plano-a.mp4 \
  --json media/ecc-video/combeiro-base-v1-qa.json
```

O corte exportado é uma base silenciosa. Conserve os brutos, a locução aprovada e os trechos sincronizados. No Estúdio, alinhe o ritmo à fala e importe a base ou os planos tratados quando precisar mover cenas individualmente. O FCPXML, a EDL e os clipes associados servem para levar a montagem a um editor compatível. Siga para [video-editing](../video-editing/SKILL.md) para concluir.

Fonte [Taste Application do ECC](https://github.com/affaan-m/ECC/blob/c05b2d6614f62f6db0047669aa4eefb223d478f9/skills/taste-application/SKILL.md).
