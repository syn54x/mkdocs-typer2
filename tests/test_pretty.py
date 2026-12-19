import sys
import types
from enum import Enum

import click
import pytest
import typer

from mkdocs_typer2.pretty import (
    Argument,
    CommandEntry,
    CommandNode,
    Option,
    _format_option_default,
    _format_option_name,
    _format_usage,
    _parse_typer_param_line_description,
    _resolve_click_command,
    build_tree_from_click_app,
    parse_markdown_to_tree,
    tree_to_markdown,
    tree_to_markdown_list,
)


def test_parse_markdown_basic_command():
    markdown = """
# mycli
A test CLI tool

```console
$ mycli --help
```

**Arguments**:
* `name`: The name argument [required]

**Options**:
* `--verbose`: Enable verbose mode
* `--output`: Output file path [required]
"""

    result = parse_markdown_to_tree(markdown)

    assert result.name == "mycli"
    assert len(result.arguments) == 1
    assert result.arguments[0].name == "name"
    assert result.arguments[0].required

    assert len(result.options) == 2
    assert result.options[0].name == "--verbose"
    assert not result.options[0].required
    assert result.options[1].name == "--output"
    assert result.options[1].required


def test_tree_to_markdown_basic():
    cmd = CommandNode(
        name="mycli",
        description="A test CLI",
        usage="mycli --help",
        arguments=[Argument(name="input", description="Input file", required=True)],
        options=[
            Option(name="--verbose", description="Verbose output", required=False),
            Option(name="--format", description="Output format", default="json"),
        ],
    )

    markdown = tree_to_markdown(cmd)

    assert "# mycli" in markdown
    assert "A test CLI" in markdown
    assert "`mycli --help`" in markdown
    assert "`input`" in markdown
    assert "`--verbose`" in markdown
    assert "`--format`" in markdown
    assert "`json`" in markdown


def test_tree_to_markdown_with_subcommands():
    cmd = CommandNode(
        name="mycli",
        description="Root command",
        subcommands=[
            CommandNode(
                name="init",
                description="Initialize project",
                options=[Option(name="--force", description="Force init")],
            )
        ],
    )

    markdown = tree_to_markdown(cmd)

    assert "# mycli" in markdown
    assert "### init" in markdown
    assert "Initialize project" in markdown
    assert "`--force`" in markdown


def test_tree_to_markdown_with_nested_subcommands():
    cmd = CommandNode(
        name="mycli",
        description="Root command",
        subcommands=[
            CommandNode(
                name="parent",
                description="Parent command",
                subcommands=[
                    CommandNode(
                        name="child",
                        description="Child command",
                        options=[Option(name="--dry-run", description="Dry run")],
                    )
                ],
            )
        ],
    )
    markdown = tree_to_markdown(cmd)
    assert "#### Subcommands" in markdown
    assert "##### child" in markdown
    assert "`--dry-run`" in markdown


def test_empty_tables():
    cmd = CommandNode(name="mycli", description="A test CLI")

    markdown = tree_to_markdown(cmd)

    assert "*No arguments available*" in markdown
    assert "*No options available*" in markdown


def test_table_cells_escape_pipes_and_newlines():
    cmd = CommandNode(
        name="mycli",
        description="A test CLI",
        arguments=[
            Argument(
                name="path",
                description="Input file.\n\nSecond paragraph.",
                required=True,
            )
        ],
        options=[
            Option(
                name="--fmt", description="Output format: json|yaml", default="json"
            ),
            Option(name="--sep", description="Column separator", default="|"),
            Option(name="--expr", description="An expression like `a|b`"),
        ],
        commands=[CommandEntry(name="sub", description="Pipe | in help")],
    )

    markdown = tree_to_markdown(cmd)

    assert "| `path` | Input file.<br><br>Second paragraph. | Yes |" in markdown
    assert "| `--fmt` | Output format: json\\|yaml | No | `json` |" in markdown
    # A pipe inside a code span does not split the cell
    assert "| `--sep` | Column separator | No | `|` |" in markdown
    assert "| `--expr` | An expression like `a|b` | No | - |" in markdown
    assert "| `sub` | Pipe \\| in help |" in markdown


def test_table_cells_keep_escaped_pipes_and_crlf_paragraphs():
    cmd = CommandNode(
        name="mycli",
        description="A test CLI",
        options=[
            Option(name="--fmt", description="Output format: json\\|yaml"),
            Option(name="--out", description="First.\r\n\r\nSecond\r\nline."),
        ],
    )

    markdown = tree_to_markdown(cmd)

    # An already escaped pipe must not be escaped again, that would end the cell
    assert "| `--fmt` | Output format: json\\|yaml | No | - |" in markdown
    assert "| `--out` | First.<br><br>Second line. | No | - |" in markdown


def test_option_with_default():
    markdown = """
# mycli

**Options**:
* `--style`: Output style  [default: no-caps]
"""

    result = parse_markdown_to_tree(markdown)

    assert len(result.options) == 1
    assert result.options[0].name == "--style"
    assert result.options[0].description == "Output style"
    assert result.options[0].default == "no-caps"


def test_parse_typer_param_line_description():
    desc, required, default = _parse_typer_param_line_description(
        "Whether to capitalize the name  [default: no-caps]"
    )
    assert desc == "Whether to capitalize the name"
    assert not required
    assert default == "no-caps"

    desc, required, default = _parse_typer_param_line_description(
        "The name of the project  [required]"
    )
    assert desc == "The name of the project"
    assert required
    assert default is None


@pytest.mark.parametrize(
    "usage_text",
    [
        "```console\n$ mycli run\n```",
        "```console\n$ mycli run --help\n```",
    ],
)
def test_parse_usage_section(usage_text):
    markdown = f"""
# mycli

{usage_text}
"""
    result = parse_markdown_to_tree(markdown)
    assert result.usage is not None
    assert result.usage.startswith("mycli")


def test_parse_markdown_with_descriptions():
    """Test that descriptions are properly parsed from the markdown."""
    markdown = """
# mycli

A test CLI tool with description

## `command`

Command description spans
multiple lines with details

```console
$ mycli command
```

**Arguments**:
* `name`: The name argument [required]

**Options**:
* `--verbose`: Enable verbose mode
"""
    tree = parse_markdown_to_tree(markdown)

    # Check root command description
    assert tree.name == "mycli"
    assert "A test CLI tool with description" in tree.description

    # Check subcommand description
    assert len(tree.subcommands) == 1
    subcommand = tree.subcommands[0]
    assert subcommand.name == " `command`"
    assert "Command description spans" in subcommand.description
    assert "multiple lines with details" in subcommand.description


def test_parse_typer_generated_docs():
    """Test parsing the actual format generated by the Typer CLI tool."""
    markdown = """
# `typer`

A sample CLI

**Usage**:

```console
$ typer [OPTIONS] COMMAND [ARGS]...
```

**Options**:

* `--install-completion`: Install completion for the current shell.
* `--show-completion`: Show completion for the current shell, to copy it or customize the installation.
* `--help`: Show this message and exit.

**Commands**:

* `docs`: Generate docs for a project
* `hello`: Some docstring content

## `typer docs`

Generate docs for a project

**Usage**:

```console
$ typer docs [OPTIONS]
```

**Options**:

* `--name TEXT`: The name of the project  [required]
* `--help`: Show this message and exit.

## `typer hello`

Some docstring content

**Usage**:

```console
$ typer hello [OPTIONS] NAME
```

**Arguments**:

* `NAME`: The name of the person to greet  [required]

**Options**:

* `--caps / --no-caps`: Whether to capitalize the name  [default: no-caps]
* `--color TEXT`: The color of the output
* `--help`: Show this message and exit.
"""
    tree = parse_markdown_to_tree(markdown)

    # Check root command
    assert tree.name == "typer"
    assert "A sample CLI" in tree.description

    # Check subcommands
    assert len(tree.subcommands) == 2

    # Check docs subcommand
    docs_cmd = next(cmd for cmd in tree.subcommands if "typer docs" in cmd.name)
    assert "Generate docs for a project" in docs_cmd.description
    assert docs_cmd.usage == "typer docs [OPTIONS]"
    assert len(docs_cmd.options) > 0
    assert any(opt.name == "--name TEXT" for opt in docs_cmd.options)

    # Check hello subcommand
    hello_cmd = next(cmd for cmd in tree.subcommands if "typer hello" in cmd.name)
    assert "Some docstring content" in hello_cmd.description
    assert hello_cmd.usage == "typer hello [OPTIONS] NAME"
    assert len(hello_cmd.arguments) > 0
    assert len(hello_cmd.options) > 0
    assert any(arg.name == "NAME" for arg in hello_cmd.arguments)
    caps_opt = next(
        opt for opt in hello_cmd.options if opt.name == "--caps / --no-caps"
    )
    assert caps_opt.description == "Whether to capitalize the name"
    assert caps_opt.default == "no-caps"
    assert "[default:" not in caps_opt.description


def test_parse_markdown_with_commands():
    markdown = """
# mycli

**Commands**:
* `foo`: Foo command description
* `bar`: Bar command description
"""
    result = parse_markdown_to_tree(markdown)
    assert len(result.commands) == 2
    assert result.commands[0].name == "foo"
    assert result.commands[0].description == "Foo command description"
    assert result.commands[1].name == "bar"
    assert result.commands[1].description == "Bar command description"


def test_tree_to_markdown_with_commands():
    cmd = CommandNode(
        name="mycli",
        description="A test CLI",
        commands=[
            CommandEntry(name="foo", description="Foo command description"),
            CommandEntry(name="bar", description="Bar command description"),
        ],
    )
    markdown = tree_to_markdown(cmd)
    assert "| Name | Description |" in markdown
    assert "`foo`" in markdown and "Foo command description" in markdown
    assert "`bar`" in markdown and "Bar command description" in markdown


def test_tree_to_markdown_no_commands():
    """Test that commands table shows 'No commands available' when empty."""
    cmd = CommandNode(name="test", commands=[])
    result = tree_to_markdown(cmd)
    assert "*No commands available*" in result


def test_parse_markdown_with_line_breaks():
    """Test that line breaks in help text are preserved."""
    markdown = """# mycli

A test CLI tool

This is a multi-line help message.

```console
$ mycli --help
```

**Arguments**:
* `name`: The name argument [required]

**Options**:
* `--verbose`: Enable verbose mode
"""
    tree = parse_markdown_to_tree(markdown)

    # Check that line breaks are preserved in the description
    assert tree.name == "mycli"
    assert "A test CLI tool" in tree.description
    assert "This is a multi-line help message." in tree.description
    # Verify there's a line break between the two lines
    assert "\n" in tree.description
    assert tree.description.count("\n") >= 1


def test_parse_markdown_without_root_heading():
    markdown = """
No heading here

**Options**:
* `--verbose`: Enable verbose mode
"""
    tree = parse_markdown_to_tree(markdown)
    assert tree.name == "Unknown Command"


def test_parse_markdown_with_nested_subcommand():
    markdown = """
# mycli

## `parent`

Parent description

### `child`

Child description

```console
$ mycli parent child
```
"""
    tree = parse_markdown_to_tree(markdown)
    assert len(tree.subcommands) == 1
    assert len(tree.subcommands[0].subcommands) == 1
    assert "Child description" in tree.subcommands[0].subcommands[0].description


def test_build_tree_from_click_app():
    tree = build_tree_from_click_app("mkdocs_typer2.cli.cli", "app")
    assert tree.name == "app"
    assert tree.subcommands
    assert any(cmd.name == "docs" for cmd in tree.commands)
    export = next(node for node in tree.subcommands if node.name == "export")
    option_names = {opt.name for opt in export.options}
    assert "--detail [full|minimal]" in option_names
    assert "--format [json|yaml|markdown]" in option_names
    # Click renders INTEGER; Typer's own help formatting renders <int>
    assert option_names & {"--retries INTEGER", "--retries <int>"}
    assert "--config PATH" in option_names


def test_build_tree_from_click_app_includes_choice_options():
    module = types.ModuleType("tests.choice_module")
    module.app = typer.Typer()

    class Mode(str, Enum):
        a = "a"
        b = "b"
        c = "c"

    # Typer >= 0.29 removed click_type and the `.type` attribute on options
    @module.app.command()
    def run(mode: Mode = typer.Option(Mode.a, help="Mode to use")):
        pass

    sys.modules[module.__name__] = module
    try:
        tree = build_tree_from_click_app(module.__name__, "app")
        mode_option = next(opt for opt in tree.options if opt.name.startswith("--mode"))
        assert mode_option.name == "--mode [a|b|c]"
        assert mode_option.default == "a"
        markdown = tree_to_markdown(tree)
        assert "`--mode [a|b|c]`" in markdown
        list_markdown = tree_to_markdown_list(tree)
        assert "`--mode [a|b|c]`" in list_markdown
    finally:
        del sys.modules[module.__name__]


def test_build_tree_from_click_app_falls_back_to_default():
    module = types.ModuleType("tests.fake_module")
    module.app = typer.Typer()

    @module.app.command()
    def hello():
        return None

    sys.modules[module.__name__] = module
    try:
        tree = build_tree_from_click_app(module.__name__, "missing")
        assert tree.name == "missing"
    finally:
        del sys.modules[module.__name__]


def test_build_tree_from_click_app_missing_app_raises():
    module = types.ModuleType("tests.fake_module_missing")
    sys.modules[module.__name__] = module
    try:
        with pytest.raises(ValueError, match="Unable to resolve Typer app"):
            build_tree_from_click_app(module.__name__, "")
    finally:
        del sys.modules[module.__name__]


def test_resolve_click_command_variants():
    app = typer.Typer()

    @app.command()
    def hello():
        return None

    assert _resolve_click_command(app).name == "hello"
    command = click.Command("cmd")
    assert _resolve_click_command(command) is command
    with pytest.raises(ValueError, match="Resolved object is not a Typer or Click"):
        _resolve_click_command(object())


def test_format_option_helpers():
    ctx = click.Context(click.Command("cmd"))
    opt = click.Option(["--caps/--no-caps"], default=False, help="Caps")
    assert _format_option_name(opt, ctx) == "--caps / --no-caps"
    assert _format_option_default(opt) == "no-caps"
    opt_true = click.Option(["--caps/--no-caps"], default=True, help="Caps")
    assert _format_option_default(opt_true) == "caps"
    assert _format_option_default(click.Option(["--name"], default=None)) is None


def test_format_usage_prefix():
    assert _format_usage("Usage: mycli [OPTIONS]") == "mycli [OPTIONS]"
    assert _format_usage("") is None


def test_tree_to_markdown_list_format():
    tree = CommandNode(
        name="mycli",
        description="A test CLI",
        usage="mycli [OPTIONS] COMMAND [ARGS]...",
        arguments=[Argument(name="NAME", description="The name", required=True)],
        options=[
            Option(name="--verbose", description="Verbose output", default="false"),
            Option(name="--required", description="Required opt", required=True),
        ],
        commands=[CommandEntry(name="run", description="Run command")],
    )
    markdown = tree_to_markdown_list(tree)
    assert "* `NAME`" in markdown
    assert "* `--verbose`" in markdown
    assert "* `--required`" in markdown
    assert "* `run`" in markdown


def test_tree_to_markdown_list_empty_sections():
    tree = CommandNode(name="mycli")
    markdown = tree_to_markdown_list(tree)
    assert "*No arguments available*" in markdown
    assert "*No options available*" in markdown
    assert "*No commands available*" in markdown
    assert "*No usage specified*" in markdown


def test_tree_to_markdown_list_with_nested_subcommands():
    tree = CommandNode(
        name="mycli",
        subcommands=[
            CommandNode(
                name="parent",
                subcommands=[
                    CommandNode(
                        name="child",
                        options=[Option(name="--x", description="X option")],
                    )
                ],
            )
        ],
    )
    markdown = tree_to_markdown_list(tree)
    assert "#### Subcommands" in markdown
    assert "##### child" in markdown
    assert "`--x`" in markdown


def test_parse_markdown_with_commands_fallback():
    markdown = """
# mycli

**Commands**:
* `foo`
"""
    tree = parse_markdown_to_tree(markdown)
    assert tree.commands[0].name == "foo"


def test_legacy_pretty_default_only_in_default_column():
    markdown = """
# mycli

**Options**:
* `--caps / --no-caps`: Whether to capitalize the name  [default: no-caps]
"""
    table = tree_to_markdown(parse_markdown_to_tree(markdown))
    assert "Whether to capitalize the name  [default: no-caps]" not in table
    assert "`no-caps`" in table


def test_parse_markdown_nested_command_without_parent():
    markdown = """
# mycli

### `orphan`

Orphan description

```console
$ mycli orphan
```
"""
    tree = parse_markdown_to_tree(markdown)
    assert len(tree.subcommands) == 1
    assert "Orphan description" in tree.subcommands[0].description
