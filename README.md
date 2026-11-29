# Data Mozaic

Data Mozaic é uma plataforma multilíngue e modular para aquisição e engenharia de dados. O repositório contém um fluxo controlado que conecta descoberta/autoria Scout, Playbooks declarativos, builds verificáveis, releases aprovadas, execução Scrapy protegida, Gateway, coordenação durável, publicação BC05 e custody BC06.

O baseline M9 foi integrado ao `main` pelo PR #31. A aceitação registrada é controlada e não significa frota produtiva, identidade operacional corporativa, autorização geral de fontes externas ou deployment de agente protegido. O estado, os limites e as fontes de verdade ficam no [índice de arquitetura](docs/architecture/README.md) e no [roadmap](docs/roadmap/implementation.md).

## Comece aqui

- [Arquitetura e ownership dos contextos](docs/architecture/README.md)
- [Modelo de domínio e bounded contexts](docs/architecture/domain.md)
- [Contratos, segurança e governança](docs/architecture/contracts-security.md)
- [Desenvolvimento, comandos e verificações](docs/development/standards.md)
- [ADRs e seu estado](docs/architecture/decisions/README.md)
- [Runbooks operacionais](docs/operations/acquisition-operational-baseline.md), [Scout](docs/operations/scout-recovery.md), [autoria de Playbook](docs/operations/capture-playbook-drafts.md)
- [Avaliação M9 — evidência do snapshot pré-merge](docs/architecture/assessments/acquisition-operational-baseline-2026-11-27.md)
- [Programa de rebaseline R0–R0.2](docs/architecture/assessments/rebaseline-r0/00-executive-assessment.md) e [baseline de decisões R0.2](docs/architecture/assessments/rebaseline-r0/r02/00-executive-decision-baseline.md)

ADRs permanecem Proposed até aprovação humana explícita. Schemas em `draft/`, assessments históricos e recomendações de roadmap não promovem contratos ou decisões.

## Ambiente local

O workspace Python usa `uv`. Com `uv` instalado, execute `make sync` para instalar dependências travadas e `make check` para os checks offline do repositório. `make ci` é a entrada equivalente usada pelo CI. Alvos de integração podem iniciar serviços ou modificar estado local; inspecione o target e use apenas os ambientes descartáveis/documentados pelo owner.

A demonstração Scout abaixo é offline e ilustrativa; não é navegação genérica nem autorização para acessar uma fonte:

```sh
PYTHONPATH=apps/scout uv run --locked python -m scout
```

Consulte o runbook Scout para os requisitos de policy e isolamento antes de usar ferramentas de authoring. A execução de collectors é determinística: IA pode auxiliar investigação e autoria, não escolher ações de runtime.
