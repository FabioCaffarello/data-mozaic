# Padrões de engenharia

## Fluxo de contribuição

Trabalhe em branch própria e integre por pull request revisado; não faça push direto em `main`. Cada PR descreve problema, mudanças, decisões, verificações, riscos e limitações. Proteção de branch e checks obrigatórios dependem de configuração no GitHub; este repositório não os configura automaticamente. A criação de commits, push e PR depende de autorização aplicável.

O fluxo de desenvolvimento é sequencial e usa o checkout principal: verifique e preserve mudanças rastreadas, não rastreadas e locais; sincronize `main` somente por fast-forward quando autorizado; crie uma branch de feature com `git switch`; implemente e valide um incremento; e integre por pull request revisado. Não crie worktrees adicionais. Antes de qualquer consolidação pós-merge ou remoção futura, confirme o SHA integrado, inventarie estado rastreado/não rastreado/ignorado e prove que nenhuma implementação única ou dado local depende do worktree. Não force remoções nem apague branches, volumes ou arquivos locais como parte da transição. As regras duráveis estão em [AGENTS.md](../../AGENTS.md); ele não registra exceções de milestone ou branch temporárias.

## Ambiente e comandos

O projeto raiz é um projeto de ferramentas não publicável e membro raiz do workspace uv. `members = []` é intencional: acrescente projetos reais explicitamente, com seus próprios `pyproject.toml`; os membros compartilham resolução e `uv.lock`, portanto suas restrições precisam ser compatíveis. `.python-version` define Python 3.12 para desenvolvimento e CI; o projeto requer Python >=3.12. O CI fixa uv 0.9.8, enquanto desenvolvedores devem usar uma versão compatível com o lock. Instale uv e Make antes de começar.

| Comando | Comportamento |
|---|---|
| `make help` | lista os principais comandos públicos, agrupados por desenvolvimento/governança e operações; alvos internos não são enumerados |
| `make sync` | sincroniza dependências de desenvolvimento com `uv.lock`, sem atualizá-lo |
| `make check` | verifica lock, lint e formato Ruff, documentação, migrations, naming, dependências de arquitetura e testes offline |
| `make governance-check` | compõe documentação por snapshot candidate, integridade ADR, naming e dependências de arquitetura |
| `make hooks-install` | sincroniza e instala o hook Git de pre-commit localmente |
| `make pre-commit` | sincroniza e executa hooks sobre arquivos rastreados |
| `make ci` | sincroniza e executa `make check`, como no GitHub Actions |
| `make preflight` | diagnostica ferramentas/arquivos para a capability governance sem executar os checks |

O [guia de ambiente de desenvolvimento](environment-preflight.md) documenta capabilities específicas (`python-development`, `go-development`, `local-infrastructure` e `controlled-acquisition`), evidência de suporte e efeitos da seleção de comandos Make em `config/development/command-capabilities.json`. A seleção não executa esses comandos. O preflight usa apenas consultas de versão limitadas e presença de arquivos; arquivos `.env` nunca são lidos.

`make help` é uma lista curada de entrypoints; não substitui o Makefile, o catálogo revisado de efeitos ou o runbook do owner. O hook commit-msg é instalado em `.git/hooks` por `make hooks-install` (que sincroniza dependências antes da instalação) e executa `python3 tooling/check_commit_message.py --file`. Ele usa o Python 3.12 ou mais recente já disponível no `PATH`; o checker usa apenas a biblioteca padrão e não inicia `uv`, instala pacotes ou acessa a rede. Se o hook reportar `Executable python3 not found`, confirme `command -v python3` e `python3 --version`, instale o pré-requisito declarado e rode `make preflight`. Depois de preparar o ambiente normal de desenvolvimento, teste a entrada configurada sem criar commits neste checkout com `uv run --locked python -m unittest tests.test_developer_commands`; os testes exercitam o hook pre-commit em repositórios Git temporários.

Depois de alterar dependências ou membros, execute `uv lock` e inclua `pyproject.toml` e `uv.lock` no PR. O hook pre-commit local chama `make check`; o hook commit-msg e o CI também validam Conventional Commit com scope explícito. O CI executa `make ci` em PRs e em pushes para `main`, com token somente de leitura, sem depender de PostgreSQL ou Docker. Integração PostgreSQL fica no target opt-in `make test-integration`. Os checks não validam a sintaxe de Mermaid nem links externos. `make pre-commit` considera arquivos rastreados; antes do primeiro commit o hook `always_run` executa os checks do repositório.

## Fitness functions de governança

`make governance-check` é a entrada local para regras determinísticas. Ele também faz parte de `make check`, que é chamado pelo CI; não existe job de governança duplicado. A tabela separa regra bloqueante já aplicada de revisão humana e limites de análise.

| Regra | Autoridade e escopo | Entrada e comando | Classe e limite |
|---|---|---|---|
| `DOC-SNAPSHOT-001` | Links locais e fences dos Markdown de raiz, `docs/` e `.agents/`; paths de destino pertencem ao snapshot selecionado. | `make docs-check` usa `python tooling/check_docs.py --snapshot candidate`; candidate lê paths e conteúdo staged do índice Git. | **Bloqueante** em candidate/CI. `--snapshot committed` lê `HEAD`. `--snapshot worktree` é preview local que inclui arquivos untracked/ignored e não é prova do conteúdo publicável. Links a headings/anchors e URLs externas não são validados; links locais fora do repositório falham. |
| `ADR-IDENTITY-*`, `ADR-STATUS-*`, `ADR-INDEX-*`, `ADR-RELATION-*` | Convenções em `docs/architecture/decisions/README.md` e `template.md`: ID numérico no nome/título, status explícito, linha de índice e referências opcionais de supersession bem formadas. | `make adr-check` / `tooling/check_adrs.py`. | **Bloqueante** para identidade/status/index e integridade referencial declarada. Aceita apenas os quatro estados do template; nunca muda status nem aprova decisões. Aprovação de Accepted continua **revisão humana** e não é inferida ou validada por este checker. |
| `SKILL-META-*` | Skills rastreadas em `.agents/skills/<id>/SKILL.md` usam `name` e `description` YAML; nome coincide com o diretório. | `make skill-governance-check` valida somente arquivos rastreados, com Python e YAML local. `make governance-check` o inclui. | **Bloqueante** para formato/identidade e metadados mínimos. Não avalia a correção semântica do texto, não atribui ownership e não concede permissões. Links/fences dos skills são cobertos por `DOC-SNAPSHOT-001`. |
| `ARCH-ACCEPTANCE-IMPORT-001` | Root `AGENTS.md` e documentação de arquitetura distinguem código de produto de tooling e acceptance. | AST dos imports Python literais nas raízes de produção registradas por `tooling/check_architecture.py`. | **Bloqueante** para imports estáticos de `tests.*`, módulos internos com segmento `tests` ou `integration_tests`; diagnostic inclui arquivo e módulo importado. Não cobre import dinâmico, string/reflection, subprocess, configuração, execução runtime nem pacotes fora das raízes registradas. |
| Allowlist Python existente | `tooling/check_architecture.py` e o mapa de dependências mantido ali definem arestas internas permitidas para os módulos Python registrados. | `make architecture-check`; AST de imports diretos. | **Bloqueante** para arestas internas não classificadas/proibidas. Não é um grafo completo e não demonstra ownership de tabelas, chamadas runtime ou integração. Exceções de composição devem ter owner e justificativa no checker/revisão. |
| Naming Python existente | [Convenções de nomenclatura](naming-conventions.md). | `make naming-check`; nomes de módulos nas raízes Python configuradas. | **Bloqueante** apenas para regras documentadas e raízes configuradas. Não renomeia paths existentes e não generaliza regras a contratos ou schemas. |
| Contratos existentes | Schema e fixtures do owner em cada pacote/contexto; por exemplo, testes BC14, BC05, BC04 e resolução de contratos. | Testes dos respectivos componentes dentro de `make check`. | **Bloqueante** para os casos exercitados pelo consumidor. Não existe validador universal de lifecycle/compatibilidade; schema válido não prova compatibilidade end-to-end. |

Semântica dos snapshots de documentação:

- `candidate` (padrão CLI e usado por `make docs-check`) usa `git ls-files` e lê conteúdo do índice. Assim, uma página não staged ou um arquivo R0 local não pode tornar o candidate válido. Para testar uma nova página candidate, adicione-a ao índice de trabalho antes da validação; o checker não altera o índice.
- `committed` lê apenas `HEAD` e serve para verificar a árvore commitada independentemente de alterações locais.
- `worktree` lê os arquivos presentes no checkout, inclusive ignorados e untracked. Use apenas para visualizar o estado local; uma aprovação nesse modo não equivale a validação candidate.
- No checkout CI, `candidate` representa o índice preparado pelo checkout do commit/merge request. `make check` também executa os testes focused de documentação, ADR e arquitetura através do target `test`.

Limites de dependência: o check de arquitetura examina imports estáticos Python nas raízes explicitamente listadas e as arestas first-party mantidas no allowlist. Imports Python calculados em runtime, plugins, `importlib`, `__import__`, subprocess e dependências via configuração não são resolvidos. O novo limite produção→acceptance também é apenas Python. Go continua coberto por compilação/testes dos módulos existentes, sem classificação de imports de acceptance; build tags e módulos fora da matriz podem alterar a compilação. Não há workspace Rust neste snapshot. Código gerado dentro de uma raiz Python é analisado como Python comum; a ferramenta não sabe sua proveniência. Não se afirma completude estática ou dinâmica.

CI futura deve acrescentar checagens de tipos, compatibilidade de contratos e consumidores, state ownership, auditoria de dependências, segurança, build e proveniência de release quando existirem componentes para tal. O checker atual cobre imports estáticos diretos nos módulos Python registrados; ele não prova dependências dinâmicas nem ownership em runtime. Filtrar por componentes alterados e dependentes somente quando houver grafo confiável. Integração cobre broker/DB/storage reais em ambiente controlado; E2E usa fonte de teste autorizada. Fault injection cobre duplicação, expiração, crash e efeitos parciais. Sem metas de coverage arbitrárias.

Mudanças arquiteturais significativas exigem ADR com alternativas, trade-offs e critérios de validação. ADR Proposed não significa aprovação. Documentação deve separar estado real, proposta e hipóteses; diagramas descrevem relações nomeadas. Revisão humana é exigida para políticas de acesso, código gerado por IA e promoção de bot; privilégios e segredos mínimos. Alterações devem preservar trabalho não commitado.

As convenções para novos caminhos e identificadores estão em [naming-conventions.md](naming-conventions.md). Nomes públicos de contratos versionados são preservados.
