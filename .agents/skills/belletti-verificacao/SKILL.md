---
name: belletti-verificacao
description: Verifique alterações do Belletti SAS antes de um pull request ou de uma publicação. Use para revisar Django, migrações, PDV, estoque, suprimentos, TCG Hunter, autenticação e Estúdio de Reels com os testes do projeto.
license: MIT
metadata:
  origin: ECC v2.2.3, adaptado ao Belletti SAS
---

# Verificação do Belletti SAS

Use a revisão em fases do ECC para confirmar o comportamento alterado e registrar o que foi testado.

## 1. Escopo e ambiente

- Confirme a branch, a revisão base e os arquivos alterados. Preserve alterações que já estavam no checkout.
- Reutilize a versão de Python da CI e as dependências de `requirements.txt`. Configure Django para um banco isolado de desenvolvimento ou de teste antes de rodar comandos. Para uma verificação local rápida, `DEBUG=True` com `DATABASE_URL=sqlite:///:memory:` usa SQLite em memória. Cubra as operações que dependem de PostgreSQL com o mesmo banco usado pela CI.
- Execute os comandos a partir da raiz do repositório.

## 2. Validação do projeto

- Rode `python manage.py check` para alterações que afetam Django.
- Se modelos ou migrações mudaram, rode `python manage.py makemigrations --check --dry-run`. Examine dependências, índices, reversibilidade e migração de registros antigos. Aplique migrações apenas a um banco isolado durante esta verificação.
- Se a autenticação em `frontend/auth` mudou, rode `npm ci --no-audit --no-fund` e `npm run build` no diretório do frontend, como faz a CI.
- Rode `git diff --check` para a árvore de trabalho e confira também o diff entre a base do PR e o último commit. Use os verificadores de lint e tipos configurados no módulo, quando existirem.

## 3. Testes pelo fluxo alterado

Rode `python manage.py collectstatic --noinput` no ambiente de teste antes das suítes Django que renderizam páginas. O manifesto de arquivos estáticos é usado durante os testes.

| Área | Comandos do projeto |
| --- | --- |
| PDV, vendas, caixa e estoque | `python manage.py test vendas catalogo financeiro --noinput` |
| Suprimentos e importação | `python manage.py test suprimentos vendas financeiro --noinput` |
| Estúdio de Reels | `python manage.py test core.test_studio --noinput` e `node --test scripts/test_estudio.mjs` |
| TCG Hunter | `python manage.py test tcg_hunter --noinput` |
| Autenticação, CRM e área de trabalho | `python manage.py test seguranca.test_auth_v2 crm core.test_workspace financeiro.test_workspace --noinput` |

Use `python manage.py test --noinput` para a suíte geral quando a mudança afeta fluxos de vários módulos. Para mudanças visuais ou de interação, verifique também o caminho da tela que o usuário percorre.

## 4. Revisão e resultado

- Revise permissões, CSRF e tratamento de dados sensíveis no código alterado. Relate possíveis segredos pelo arquivo e pela localização, omitindo o valor.
- Para operações que gravam dados, confira atomicidade, repetição após falha e concorrência. No PDV, compare venda, estoque e caixa. Nas importações, confira unidades, totais e casos em que só parte do conteúdo é válida.
- Informe os comandos executados, os testes que passaram, as falhas e as verificações pendentes. Se um teste falhar, compare com a mesma checagem na revisão base quando precisar distinguir uma regressão de uma falha preexistente.

Baseado em [Verification Loop do ECC](https://github.com/affaan-m/ECC/blob/c05b2d6614f62f6db0047669aa4eefb223d478f9/skills/verification-loop/SKILL.md) e [Django Verification do ECC](https://github.com/affaan-m/ECC/blob/c05b2d6614f62f6db0047669aa4eefb223d478f9/skills/django-verification/SKILL.md).
