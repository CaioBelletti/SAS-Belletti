# ECC no Estúdio de Reels

O fluxo converte referências em medidas de cor e ritmo, aplica essas decisões a planos locais e prepara uma base para finalizar no Estúdio. As três skills aparecem no Codex ao abrir o repositório.

| Skill | Entrada | Entrega |
| --- | --- | --- |
| `$taste-distillation` | Vídeos de referência | Perfil de cor, distribuição dos cortes, LUT e quadros de análise |
| `$taste-application` | Perfil e planos locais | MP4 visual, planos tratados, FCPXML, EDL e relatório opcional |
| `$video-editing` | Planos, voz, música, legendas e identidade | Montagem revisada no Estúdio e exportação final |

## Ambiente de vídeo

Use Python 3.13 e FFmpeg com `ffprobe` e `libx264` disponíveis no terminal. Instale as dependências de vídeo em um ambiente separado do Django.

```sh
python3.13 -m venv .venv-ecc-video
. .venv-ecc-video/bin/activate
python -m pip install -r scripts/ecc_video/requirements.txt
```

No Windows, use `.venv-ecc-video\Scripts\Activate.ps1` para ativar o ambiente no PowerShell.

## Do perfil à exportação

1. Guarde referências, tomadas e perfis sob `media/ecc-video/` para que a mídia de produção fique fora do Git.
2. Crie um perfil com os comandos de [Taste Distillation](../.agents/skills/taste-distillation/SKILL.md).
3. Monte e revise o corte com [Taste Application](../.agents/skills/taste-application/SKILL.md). Mantenha o diretório de planos junto ao FCPXML ou à EDL, pois a linha do tempo referencia esses arquivos.
4. Importe os planos ou a base silenciosa no Estúdio. Edite títulos, voz, música e legendas em [Video Editing](../.agents/skills/video-editing/SKILL.md). A cor da base já foi aplicada. Use o LUT avulso para preparar planos que ainda precisam receber o tratamento.

Os scripts são cópias selecionadas do ECC v2.2.3 para executar com mídia local. As instruções de uso foram adaptadas ao Estúdio. Veja a [origem do código](../scripts/ecc_video/SOURCE.md), a [licença MIT](licencas/ecc-MIT.txt) e o [catálogo completo](catalogo-skills-ecc.md).
