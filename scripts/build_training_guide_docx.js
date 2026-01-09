const { Document, Packer, Paragraph, TextRun, Table, TableRow, TableCell,
        Header, Footer, AlignmentType, LevelFormat, TableOfContents, HeadingLevel,
        BorderStyle, WidthType, ShadingType, VerticalAlign, PageNumber, PageBreak } = require('docx');
const fs = require('fs');

// Shared styles
const codeFont = "Courier New";
const bodyFont = "Arial";
const tableBorder = { style: BorderStyle.SINGLE, size: 1, color: "CCCCCC" };
const cellBorders = { top: tableBorder, bottom: tableBorder, left: tableBorder, right: tableBorder };

// Helper: code block paragraph
function codeLine(text) {
  return new Paragraph({
    shading: { fill: "F5F5F5", type: ShadingType.CLEAR },
    spacing: { before: 0, after: 0 },
    indent: { left: 360 },
    children: [new TextRun({ text, font: codeFont, size: 20 })]
  });
}

// Helper: body paragraph
function body(text, opts = {}) {
  return new Paragraph({
    spacing: { before: 120, after: 120 },
    ...opts,
    children: [new TextRun({ text, font: bodyFont, size: 22 })]
  });
}

// Helper: bullet item
function bullet(text, ref = "bullet-list") {
  return new Paragraph({
    numbering: { reference: ref, level: 0 },
    children: [new TextRun({ text, font: bodyFont, size: 22 })]
  });
}

// Helper: numbered item
function numbered(text, ref) {
  return new Paragraph({
    numbering: { reference: ref, level: 0 },
    children: [new TextRun({ text, font: bodyFont, size: 22 })]
  });
}

// Helper: heading
function h1(text) {
  return new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun(text)] });
}
function h2(text) {
  return new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun(text)] });
}
function h3(text) {
  return new Paragraph({ heading: HeadingLevel.HEADING_3, children: [new TextRun(text)] });
}

function headerCell(text, width) {
  return new TableCell({
    borders: cellBorders,
    width: { size: width, type: WidthType.DXA },
    shading: { fill: "E8E8E8", type: ShadingType.CLEAR },
    verticalAlign: VerticalAlign.CENTER,
    children: [new Paragraph({
      alignment: AlignmentType.CENTER,
      children: [new TextRun({ text, bold: true, font: bodyFont, size: 20 })]
    })]
  });
}

function dataCell(text, width) {
  return new TableCell({
    borders: cellBorders,
    width: { size: width, type: WidthType.DXA },
    children: [new Paragraph({ children: [new TextRun({ text, font: bodyFont, size: 20 })] })]
  });
}

const doc = new Document({
  styles: {
    default: { document: { run: { font: bodyFont, size: 22 } } },
    paragraphStyles: [
      { id: "Title", name: "Title", basedOn: "Normal",
        run: { size: 56, bold: true, color: "000000", font: bodyFont },
        paragraph: { spacing: { before: 480, after: 240 }, alignment: AlignmentType.CENTER } },
      { id: "Heading1", name: "Heading 1", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { size: 36, bold: true, color: "000000", font: bodyFont },
        paragraph: { spacing: { before: 360, after: 180 }, outlineLevel: 0 } },
      { id: "Heading2", name: "Heading 2", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { size: 28, bold: true, color: "000000", font: bodyFont },
        paragraph: { spacing: { before: 240, after: 120 }, outlineLevel: 1 } },
      { id: "Heading3", name: "Heading 3", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { size: 24, bold: true, color: "000000", font: bodyFont },
        paragraph: { spacing: { before: 180, after: 60 }, outlineLevel: 2 } }
    ]
  },
  numbering: {
    config: [
      { reference: "bullet-list",
        levels: [{ level: 0, format: LevelFormat.BULLET, text: "\u2022", alignment: AlignmentType.LEFT,
          style: { paragraph: { indent: { left: 720, hanging: 360 } } } }] },
      { reference: "num-prereq",
        levels: [{ level: 0, format: LevelFormat.DECIMAL, text: "%1.", alignment: AlignmentType.LEFT,
          style: { paragraph: { indent: { left: 720, hanging: 360 } } } }] },
      { reference: "num-scenario1",
        levels: [{ level: 0, format: LevelFormat.DECIMAL, text: "%1.", alignment: AlignmentType.LEFT,
          style: { paragraph: { indent: { left: 720, hanging: 360 } } } }] },
      { reference: "num-scenario2",
        levels: [{ level: 0, format: LevelFormat.DECIMAL, text: "%1.", alignment: AlignmentType.LEFT,
          style: { paragraph: { indent: { left: 720, hanging: 360 } } } }] },
      { reference: "num-scenario3",
        levels: [{ level: 0, format: LevelFormat.DECIMAL, text: "%1.", alignment: AlignmentType.LEFT,
          style: { paragraph: { indent: { left: 720, hanging: 360 } } } }] }
    ]
  },
  sections: [{
    properties: {
      page: { margin: { top: 1440, right: 1440, bottom: 1440, left: 1440 } }
    },
    headers: {
      default: new Header({ children: [new Paragraph({
        alignment: AlignmentType.RIGHT,
        children: [new TextRun({ text: "aeo-crucible Training Guide", font: bodyFont, size: 18, italics: true })]
      })] })
    },
    footers: {
      default: new Footer({ children: [new Paragraph({
        alignment: AlignmentType.CENTER,
        children: [
          new TextRun({ text: "Page ", font: bodyFont, size: 18 }),
          new TextRun({ children: [PageNumber.CURRENT], font: bodyFont, size: 18 }),
          new TextRun({ text: " of ", font: bodyFont, size: 18 }),
          new TextRun({ children: [PageNumber.TOTAL_PAGES], font: bodyFont, size: 18 })
        ]
      })] })
    },
    children: [
      // Title Page
      new Paragraph({ spacing: { before: 2400 } }),
      new Paragraph({ heading: HeadingLevel.TITLE, children: [new TextRun("aeo-crucible")] }),
      new Paragraph({
        alignment: AlignmentType.CENTER,
        spacing: { before: 120, after: 480 },
        children: [new TextRun({ text: "Training Guide", font: bodyFont, size: 40, bold: true })]
      }),
      new Paragraph({
        alignment: AlignmentType.CENTER, spacing: { before: 960 },
        children: [new TextRun({ text: "Multi-Model AI Orchestration CLI", font: bodyFont, size: 24 })]
      }),
      new Paragraph({ spacing: { before: 1440 } }),
      new Paragraph({
        alignment: AlignmentType.CENTER,
        children: [new TextRun({ text: "Audience: Product Engineers, Product Owners, Product Managers", font: bodyFont, size: 22 })]
      }),
      new Paragraph({
        alignment: AlignmentType.CENTER, spacing: { before: 240 },
        children: [new TextRun({ text: "Document Date: January 2026", font: bodyFont, size: 22 })]
      }),
      new Paragraph({
        alignment: AlignmentType.CENTER, spacing: { before: 120 },
        children: [new TextRun({ text: "Version: 0.1.0", font: bodyFont, size: 22 })]
      }),
      new Paragraph({ children: [new PageBreak()] }),

      // Table of Contents
      h1("Table of Contents"),
      new TableOfContents("Table of Contents", { hyperlink: true, headingStyleRange: "1-3" }),
      body("Note: Update the table of contents in Microsoft Word by right-clicking and selecting 'Update Field'."),
      new Paragraph({ children: [new PageBreak()] }),

      // 1. Purpose and Audience
      h1("1. Purpose and Audience"),
      body("This guide provides practical instructions for using the aeo-crucible command-line interface (CLI). The tool orchestrates iterative AI workflows where one model creates plans and another critiques them, enabling refinement through multiple review cycles."),
      body("Target readers:"),
      bullet("Product Engineers integrating AI planning into development workflows"),
      bullet("Product Owners managing iterative requirement refinement"),
      bullet("Product Managers seeking automated plan-review cycles"),
      body("By the end of this guide, you will be able to initialize the system, run planning and review activities, and customize configurations using the registry commands."),
      new Paragraph({ children: [new PageBreak()] }),

      // 2. Prerequisites and Assumptions
      h1("2. Prerequisites and Assumptions"),
      body("Before using aeo-crucible, ensure the following:"),
      numbered("Python 3.12 is installed and available in your PATH.", "num-prereq"),
      numbered("The aeo-crucible package is installed (via uv sync or pip install).", "num-prereq"),
      numbered("A curated configuration catalog has been imported into the SQLite database.", "num-prereq"),
      numbered("At least one AI provider CLI is available (Claude, Codex, or Gemini).", "num-prereq"),
      numbered("Environment variables or a .env file are configured with required API keys.", "num-prereq"),
      body("Assumption: This guide assumes a working configuration is already loaded. If not, use the import command to load a catalog before proceeding."),
      new Paragraph({ children: [new PageBreak()] }),

      // 3. Command Index
      h1("3. Command Index"),
      body("The following table summarizes the primary commands available in aeo-crucible."),
      new Table({
        columnWidths: [2400, 6960],
        rows: [
          new TableRow({ children: [headerCell("Command", 2400), headerCell("Description", 6960)] }),
          new TableRow({ children: [dataCell("init", 2400), dataCell("Initialize an empty SQLite database with schema and migrations.", 6960)] }),
          new TableRow({ children: [dataCell("import", 2400), dataCell("Import curated catalog YAML files from a directory or file.", 6960)] }),
          new TableRow({ children: [dataCell("import-yaml", 2400), dataCell("Import a legacy single-file YAML configuration artifact.", 6960)] }),
          new TableRow({ children: [dataCell("plan", 2400), dataCell("Run the plan activity with optional recipe and loop overrides.", 6960)] }),
          new TableRow({ children: [dataCell("review", 2400), dataCell("Run the review activity on a file or directory.", 6960)] }),
          new TableRow({ children: [dataCell("run", 2400), dataCell("Run an arbitrary activity/recipe combination.", 6960)] }),
          new TableRow({ children: [dataCell("config validate", 2400), dataCell("Validate DB-backed configuration without writing changes.", 6960)] }),
          new TableRow({ children: [dataCell("providers list", 2400), dataCell("List all registered AI providers.", 6960)] }),
          new TableRow({ children: [dataCell("roles list", 2400), dataCell("List all role presets with their configurations.", 6960)] }),
          new TableRow({ children: [dataCell("profiles list", 2400), dataCell("List all profiles with slot-to-role mappings.", 6960)] }),
          new TableRow({ children: [dataCell("recipes list", 2400), dataCell("List all recipes with activity and loop settings.", 6960)] }),
          new TableRow({ children: [dataCell("prompts list", 2400), dataCell("List all prompt templates.", 6960)] })
        ]
      }),
      new Paragraph({ children: [new PageBreak()] }),

      // 4. Global Options
      h1("4. Global Options"),
      body("These options apply to all aeo-crucible commands:"),
      new Table({
        columnWidths: [2160, 7200],
        rows: [
          new TableRow({ children: [headerCell("Option", 2160), headerCell("Description", 7200)] }),
          new TableRow({ children: [dataCell("--db PATH", 2160), dataCell("Path to SQLite database. Defaults to ~/.config/aeo-crucible/aeo-crucible.db", 7200)] }),
          new TableRow({ children: [dataCell("--cwd PATH", 2160), dataCell("Working directory for resolving relative paths.", 7200)] }),
          new TableRow({ children: [dataCell("--env-file PATH", 2160), dataCell("Optional .env file for provider API keys and secrets.", 7200)] }),
          new TableRow({ children: [dataCell("--json", 2160), dataCell("Emit machine-readable JSON output to stdout.", 7200)] }),
          new TableRow({ children: [dataCell("--quiet", 2160), dataCell("Suppress non-essential output.", 7200)] })
        ]
      }),
      body("Example with global options:"),
      codeLine("aeo-crucible --db ./project.db --json plan \"Create user auth\""),
      new Paragraph({ children: [new PageBreak()] }),

      // 5. Core Workflow Commands
      h1("5. Core Workflow Commands"),

      h2("5.1 Initializing the Database"),
      body("Before using aeo-crucible, initialize the SQLite database:"),
      codeLine("aeo-crucible init"),
      body("This creates the database schema and applies all migrations. The default location is ~/.config/aeo-crucible/aeo-crucible.db."),

      h2("5.2 Importing Configuration"),
      body("Import a curated catalog from a directory:"),
      codeLine("aeo-crucible import docs/catalog/"),
      body("Or import a legacy single-file YAML:"),
      codeLine("aeo-crucible import-yaml legacy/plan-review-loop.yaml"),

      h2("5.3 Running the Plan Activity"),
      body("The plan command initiates a plan-review loop. A planner model generates a plan, then a reviewer critiques it, and the planner refines based on feedback."),
      codeLine("aeo-crucible plan \"Describe the feature\" --recipe plan-review-loop"),
      body("Options:"),
      bullet("--recipe <name>: Select a specific recipe configuration."),
      bullet("--loops N: Override the number of review iterations (1-10)."),
      bullet("--out PATH: Write the output artifact to a specific path."),
      bullet("--touch-up TEXT: Provide incremental refinement instructions."),
      bullet("--stream / --no-stream: Enable or disable streaming output."),
      bullet("--image PATH: Include image inputs (paths or URLs)."),

      h2("5.4 Running the Review Activity"),
      body("The review command analyzes an existing file or directory:"),
      codeLine("aeo-crucible review path/to/file.md --recipe code-review"),
      body("Options:"),
      bullet("--recipe <name>: Select a specific recipe configuration."),
      bullet("--out PATH: Write the review output to a specific path."),
      bullet("--stream / --no-stream: Enable or disable streaming output."),

      h2("5.5 Using the Generic Run Command"),
      body("For advanced usage, the run command allows specifying activity and input sources:"),
      codeLine("aeo-crucible run --activity plan --recipe plan-review-loop --input-file requirements.txt"),
      codeLine("aeo-crucible run --activity review --recipe code-review --target src/"),
      new Paragraph({ children: [new PageBreak()] }),

      // 6. Output Modes
      h1("6. Output Modes"),
      body("aeo-crucible supports two output modes controlled by global options:"),

      h2("6.1 Human-Readable Output (Default)"),
      body("Without flags, the CLI prints formatted messages suitable for terminal reading. Warnings appear in yellow; errors cause non-zero exit codes."),

      h2("6.2 JSON Output"),
      body("Use --json for machine-readable output, suitable for CI/CD pipelines or scripting:"),
      codeLine("aeo-crucible --json plan \"Add login feature\" --recipe plan-review-loop"),
      body("The JSON response includes:"),
      bullet("ok: Boolean indicating success or failure."),
      bullet("run_id: Unique identifier for the run."),
      bullet("status: Final status (completed, failed)."),
      bullet("output_path: Path to the generated artifact."),
      bullet("artifact_dir: Directory containing all run artifacts."),
      bullet("errors / warnings: Arrays of any issues encountered."),

      h2("6.3 Quiet Mode"),
      body("Use --quiet to suppress informational messages while still receiving errors:"),
      codeLine("aeo-crucible --quiet plan \"Quick task\" --loops 1"),
      new Paragraph({ children: [new PageBreak()] }),

      // 7. Scenarios
      h1("7. Scenarios"),

      h2("Scenario 1: Creating a Feature Plan"),
      h3("Goal"),
      body("Generate a refined implementation plan for a new feature using iterative AI review."),
      h3("Steps"),
      numbered("Ensure the database is initialized and configuration is imported.", "num-scenario1"),
      numbered("Run the plan command with your requirement text.", "num-scenario1"),
      numbered("Review the output artifact for completeness.", "num-scenario1"),
      numbered("Optionally refine with --touch-up for additional requirements.", "num-scenario1"),
      h3("Example Commands"),
      codeLine("aeo-crucible init"),
      codeLine("aeo-crucible import docs/catalog/"),
      codeLine("aeo-crucible plan \"Implement user registration with email verification\" \\"),
      codeLine("    --recipe plan-review-loop --loops 3 --out plans/registration.md"),
      h3("Expected Output"),
      body("The command creates plans/registration.md containing a structured plan document. Console output shows progress through each loop iteration. A summary displays the run_id, status, and output path upon completion."),

      h2("Scenario 2: Reviewing an Architecture Document"),
      h3("Goal"),
      body("Obtain AI-generated feedback on an existing architecture document."),
      h3("Steps"),
      numbered("Locate the document or directory to review.", "num-scenario2"),
      numbered("Run the review command targeting that path.", "num-scenario2"),
      numbered("Examine the generated review output.", "num-scenario2"),
      h3("Example Commands"),
      codeLine("aeo-crucible review docs/architecture.md --recipe doc-review"),
      codeLine("# Or review an entire directory:"),
      codeLine("aeo-crucible review src/components/ --out reviews/components-review.md"),
      h3("Expected Output"),
      body("The review output appears at .aeo-crucible/review.md by default, or at the path specified with --out. The file contains structured feedback from the reviewer model, including observations, concerns, and recommendations."),

      h2("Scenario 3: Running a Plan from File Input"),
      h3("Goal"),
      body("Use a pre-written requirements file as input for the planning activity."),
      h3("Steps"),
      numbered("Create a text file containing detailed requirements.", "num-scenario3"),
      numbered("Run the generic run command with --input-file.", "num-scenario3"),
      numbered("Verify the output artifact.", "num-scenario3"),
      h3("Example Commands"),
      codeLine("# requirements.txt contains detailed feature requirements"),
      codeLine("aeo-crucible run --activity plan --recipe plan-review-loop \\"),
      codeLine("    --input-file requirements.txt --out plans/output.md --loops 2"),
      h3("Expected Output"),
      body("The tool reads requirements.txt, passes the content to the planner, and executes the specified number of review loops. The final plan is written to plans/output.md. Console output confirms each step completion with duration metrics."),
      new Paragraph({ children: [new PageBreak()] }),

      // 8. Troubleshooting
      h1("8. Troubleshooting"),

      h2("8.1 Common Errors"),
      new Table({
        columnWidths: [3600, 5760],
        rows: [
          new TableRow({ children: [headerCell("Error", 3600), headerCell("Solution", 5760)] }),
          new TableRow({ children: [dataCell("Recipe not found: <name>", 3600), dataCell("Verify the recipe exists using 'recipes list'. Import a catalog if missing.", 5760)] }),
          new TableRow({ children: [dataCell("Provider missing for role", 3600), dataCell("Ensure the provider is registered via 'providers list' and the role references a valid provider.", 5760)] }),
          new TableRow({ children: [dataCell("Working directory does not exist", 3600), dataCell("Check --cwd path or recipe default_cwd setting. Create the directory if needed.", 5760)] }),
          new TableRow({ children: [dataCell("Multiple recipes available", 3600), dataCell("Use --recipe to explicitly select one when multiple recipes match the activity.", 5760)] }),
          new TableRow({ children: [dataCell("Prompt missing for activity/slot/stage", 3600), dataCell("Import prompts using 'prompts import' or verify the prompt family configuration.", 5760)] }),
          new TableRow({ children: [dataCell("Exit code 3", 3600), dataCell("Validation or configuration error. Check the error message and fix the configuration.", 5760)] }),
          new TableRow({ children: [dataCell("Exit code 4", 3600), dataCell("Runtime error during execution. Check provider connectivity and API keys.", 5760)] })
        ]
      }),

      h2("8.2 Validation"),
      body("Run configuration validation before executing activities:"),
      codeLine("aeo-crucible config validate"),
      body("This checks all providers, roles, profiles, recipes, and prompts without making changes."),

      h2("8.3 Debugging Tips"),
      bullet("Use --json to capture structured error information for analysis."),
      bullet("Check the artifact_dir for detailed interaction logs from each step."),
      bullet("Verify environment variables or .env file contains required API keys."),
      bullet("Use 'providers show <name>' to inspect provider configuration details."),
      new Paragraph({ children: [new PageBreak()] }),

      // 9. Index
      h1("9. Index"),
      new Table({
        columnWidths: [4680, 4680],
        rows: [
          new TableRow({ children: [headerCell("Term", 4680), headerCell("Section", 4680)] }),
          new TableRow({ children: [dataCell("Activity", 4680), dataCell("5.3, 5.4, 5.5", 4680)] }),
          new TableRow({ children: [dataCell("Catalog import", 4680), dataCell("5.2", 4680)] }),
          new TableRow({ children: [dataCell("Configuration validation", 4680), dataCell("8.2", 4680)] }),
          new TableRow({ children: [dataCell("Database initialization", 4680), dataCell("5.1", 4680)] }),
          new TableRow({ children: [dataCell("Global options", 4680), dataCell("4", 4680)] }),
          new TableRow({ children: [dataCell("JSON output", 4680), dataCell("6.2", 4680)] }),
          new TableRow({ children: [dataCell("Loops", 4680), dataCell("5.3, 7.1, 7.3", 4680)] }),
          new TableRow({ children: [dataCell("Plan activity", 4680), dataCell("5.3, 7.1", 4680)] }),
          new TableRow({ children: [dataCell("Profiles", 4680), dataCell("3", 4680)] }),
          new TableRow({ children: [dataCell("Prompts", 4680), dataCell("3, 8.1", 4680)] }),
          new TableRow({ children: [dataCell("Providers", 4680), dataCell("3, 8.1", 4680)] }),
          new TableRow({ children: [dataCell("Quiet mode", 4680), dataCell("6.3", 4680)] }),
          new TableRow({ children: [dataCell("Recipes", 4680), dataCell("3, 5.3, 5.4", 4680)] }),
          new TableRow({ children: [dataCell("Review activity", 4680), dataCell("5.4, 7.2", 4680)] }),
          new TableRow({ children: [dataCell("Roles", 4680), dataCell("3", 4680)] }),
          new TableRow({ children: [dataCell("Run command", 4680), dataCell("5.5, 7.3", 4680)] }),
          new TableRow({ children: [dataCell("Touch-up", 4680), dataCell("5.3", 4680)] }),
          new TableRow({ children: [dataCell("Troubleshooting", 4680), dataCell("8", 4680)] })
        ]
      }),
      body("End of document.")
    ]
  }]
});

Packer.toBuffer(doc).then(buffer => {
  fs.writeFileSync("docs/aeo-crucible-training-guide.docx", buffer);
  console.log("Created: docs/aeo-crucible-training-guide.docx");
});
