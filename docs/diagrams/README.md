# Diagram Set

All diagrams are Mermaid `.mmd` sources. They can be viewed in GitHub, VS Code, Mermaid Live Editor, or rendered with `npx mmdc`.

| File | View |
|------|------|
| `architecture.mmd` | 5-layer system architecture |
| `sequence.mmd` | packet, verification, persistence, MQTT sequence |
| `deployment.mmd` | hardware/software deployment topology |
| `data-model.mmd` | SQLite entity relationships |
| `state-machine.mmd` | NORMAL/WARNING/CRITICAL state transitions |
| `alert-flow.mmd` | security, validation, and publish decision flow |

## Optional local render

```bash
npm install -g @mermaid-js/mermaid-cli
mmdc -i docs/diagrams/architecture.mmd -o docs/diagrams/architecture.svg
mmdc -i docs/diagrams/sequence.mmd -o docs/diagrams/sequence.svg
mmdc -i docs/diagrams/deployment.mmd -o docs/diagrams/deployment.svg
mmdc -i docs/diagrams/data-model.mmd -o docs/diagrams/data-model.svg
mmdc -i docs/diagrams/state-machine.mmd -o docs/diagrams/state-machine.svg
mmdc -i docs/diagrams/alert-flow.mmd -o docs/diagrams/alert-flow.svg
```
