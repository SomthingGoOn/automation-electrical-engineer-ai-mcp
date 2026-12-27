# Automation Electrical Engineer AI MCP

[中文文档](./README.md)

**Let AI coding agents work directly with industrial automation projects** — EPLAN schematics, multi-brand PLC programs, and HMI screens — through one local Model Context Protocol (MCP) entry point.

Industrial automation is a domain AI tooling has barely touched. Engineers still trace a single signal by hand across vendor tools that don't talk to each other: an EPLAN schematic page, a PLC symbol table, an I/O mapping, an HMI screen address. This project turns that into one AI-assisted query.

## Features

- **One entry point, many backends** — a local stdio MCP orchestrator that starts backend services, reuses sessions, and forwards calls with each backend's own permissions. It never pushes tasks to project files or hardware on its own.
- **Cross-project signal tracing** — follow one signal across EPLAN drawings, PLC symbols, I/O mapping, and HMI device addresses.
- **Multi-brand PLC program reading** — list program objects and read POU source (declaration + implementation, including unsaved edits and graphical POU coverage reports) across nine PLC platforms.
- **HMI inspection** — read Weintek EasyBuilder Pro windows/controls, Siemens WinCC Unified, and MCGS projects and cross-check them against PLC symbols.
- **Built-in Inovance InoProShop service** — read/write POU code, compile with structured diagnostics, manage DUT/GVL, libraries, device configuration, and task configuration. Includes an analyze_plc_project prompt that generates an offline reverse-analysis report for unfamiliar machine programs.
- **Seven bundled agent skills** — ready-made investigation workflows installable into Codex and other MCP clients.
- **Safety-first by design** — read-only by default; anything that can touch a real machine is opt-in.

## Supported platforms

EPLAN (schematics & terminals) · Siemens TIA Portal V21 · Inovance InoProShop (built in) · Rockwell Studio 5000 · Mitsubishi GX Works2 · Omron Sysmac Studio · Delta ISPSoft · Panasonic FPWIN Pro · Beckhoff TwinCAT 3 · CODESYS V3.5 · Weintek EasyBuilder Pro · Siemens WinCC Unified · MCGS

Cross-brand capabilities depend on the corresponding local backend services and your installed vendor software, licenses, CPU types, and project formats. The public repository ships the orchestrator and the Inovance backend source.

## Installation

Requirements: Windows 10/11, Node.js 18+ (24+ for the multi-brand PLC toolkit), vendor IDEs for your platforms.

    git clone https://github.com/SomthingGoOn/automation-electrical-engineer-ai-mcp.git
    cd automation-electrical-engineer-ai-mcp
    npm ci --ignore-scripts
    npm run build

Copy the example config to a local file, fill in only the services you have installed (absolute paths), and register the orchestrator in your MCP client (Codex, Claude Code, Cursor). Inovance-only users can configure just services.inovance pointing at dist/bin.js.

## Quick start

1. engineer_services — list configured backends
2. engineer_check — verify each backend endpoint
3. engineer_tools — search tools across backends
4. engineer_read_program — read program source by absolute path
5. engineer_call — invoke a backend tool

## Safety

A wrong download can stop a production line. Guardrails: workspace path confinement; backup before modifying project files; optimistic-lock writes (expectedHash) with read-back verification; structured compile diagnostics; online PLC operations (download/start/stop) not registered unless --enable-online is passed; single-session ownership with serialized tools.

## License

MIT. Third-party sources documented in NOTICE.md.
