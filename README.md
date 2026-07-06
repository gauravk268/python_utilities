# python_utilities

A collection of standalone Python utilities built to automate real-world personal workflows — primarily around finance, file management, and productivity. Each utility lives in its own sub-folder with its own README and can be used independently.

---

## Utilities

| Utility | Description |
|---|---|
| [`MailOrganizer/`](./MailOrganizer/README.md) | Automatically downloads, decrypts, and organises bank & investment PDF statements from Gmail into a structured folder hierarchy. |

---

## Philosophy

- **Self-contained** — each utility has its own dependencies and can be dropped into any project or run standalone.
- **No credentials in source** — secrets are always read from environment variables or populated locally and excluded from version control.
- **Configurable** — behaviour is driven by constants at the top of each script or by a JSON config file, so adapting to your own use case requires minimal code changes.
- **Practical first** — these tools solve actual problems, not toy examples.

---

## Getting Started

Clone the repo and navigate to the utility you want:

```bash
git clone https://github.com/gauravk268/python_utilities.git
cd python_utilities/<UtilityName>
pip install -r requirements.txt   # if present, else see the utility README
```

Each sub-folder's `README.md` covers installation, configuration, and usage in detail.

---

## Contributing

Found a bug or have an improvement? PRs are welcome. If you're adding a new utility:

1. Create a sub-folder with a descriptive name.
2. Include a `README.md` explaining what it does, how to configure it, and how to run it.
3. Keep credentials out of source — use env vars or a local-only config file.
