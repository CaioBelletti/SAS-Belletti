# Belletti SAS

- O backend usa Django. Antes de editar um fluxo, siga as convenções do aplicativo afetado e consulte os testes existentes. Em vendas e suprimentos, considere os efeitos em estoque, caixa e financeiro.
- Use [django-patterns](.agents/skills/django-patterns/SKILL.md) como referência para alterações de ORM, transações, serviços e desempenho. Preserve a estrutura, os serviços e os comandos que o SAS já usa.
- Use [belletti-verificacao](.agents/skills/belletti-verificacao/SKILL.md) antes de abrir um PR ou concluir uma mudança que afeta o funcionamento do sistema.
- Use bancos de desenvolvimento ou de teste isolados nas verificações. Para alterações de interface, valide o fluxo afetado no navegador quando a tarefa exigir.
- Para referências e montagem de Reels, siga o [fluxo de vídeo do ECC](docs/ecc-video.md) com mídia local e conclua voz, legendas e exportação no Estúdio.
