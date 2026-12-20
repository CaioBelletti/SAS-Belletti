---
name: taste-distillation
description: Meça cor, contraste e ritmo de corte de vídeos de referência para criar um perfil visual reutilizável nos Reels do Belletti. Use quando o usuário enviar referências ou pedir consistência visual entre episódios.
license: MIT
metadata:
  origin: ECC v2.2.3, adaptado ao Belletti SAS
---

# Medir referências de vídeo

1. Reúna as referências em arquivos locais e anote qual aspecto interessa em cada uma. Use material que o usuário forneceu ou cujo uso autorizou. Para um padrão editorial novo, compare mais de um vídeo quando disponível.
2. Escolha um nome versionado para o perfil. Use um perfil por estética, por exemplo `combeiro-3d-v1` ou `compras-colecao-v1`.
3. Rode o analisador da raiz do SAS, no ambiente de vídeo descrito em [ECC e Estúdio](../../../docs/ecc-video.md).

```sh
python scripts/ecc_video/mint.py --genre combeiro-3d-v1 \
  --root media/ecc-video/perfis --refs media/referencia-a.mp4 media/referencia-b.mp4
```

O perfil contém `grade.json`, `cadence.json`, `look.cube`, quadros de referência e, quando detectadas, placas de efeitos. Confira duração e distribuição dos planos, contraste e saturação por faixa luminosa. Compare os quadros extraídos com a mídia. Use `--no-mask-ui` quando a referência já estiver limpa e a máscara de movimento estiver descartando partes relevantes.

Registre quais decisões a Belletti quer aproveitar, como tempo da abertura, famílias de cores e momentos de pausa. Use gráficos, identidade e montagem originais. Passe o perfil para [taste-application](../taste-application/SKILL.md).

Fonte [Taste Distillation do ECC](https://github.com/affaan-m/ECC/blob/c05b2d6614f62f6db0047669aa4eefb223d478f9/skills/taste-distillation/SKILL.md).
