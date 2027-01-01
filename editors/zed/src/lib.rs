use zed_extension_api::{self as zed, serde_json, settings::LspSettings, Command, LanguageServerId, Result, Worktree};

const SCHEMA: &str = "https://raw.githubusercontent.com/khanhphxm/luve/main/luve.schema.json";

struct Luve;

impl zed::Extension for Luve {
    fn new() -> Self {
        Luve
    }

    /// The program that `lsp.luve.binary` names, or else the first `luve` on the `PATH` of the project. The
    /// latter may be Rokit's, which starts the version that the project asks for. Nothing is downloaded.
    fn language_server_command(&mut self, id: &LanguageServerId, worktree: &Worktree) -> Result<Command> {
        let binary = LspSettings::for_worktree(id.as_ref(), worktree)?.binary;
        let (path, arguments, env) = binary.map_or((None, None, None), |it| (it.path, it.arguments, it.env));
        let command = path.or_else(|| worktree.which("luve")).ok_or(
            "luve is not installed, or not on your PATH. Install it, or set lsp.luve.binary.path in your settings.",
        )?;
        let mut all = worktree.shell_env();
        all.extend(env.unwrap_or_default());
        Ok(Command { command, args: arguments.unwrap_or_else(|| vec!["lsp".into()]), env: all })
    }

    /// `lsp.luve.settings`, in the section that the server asks for.
    fn language_server_workspace_configuration(
        &mut self,
        id: &LanguageServerId,
        worktree: &Worktree,
    ) -> Result<Option<serde_json::Value>> {
        let settings = LspSettings::for_worktree(id.as_ref(), worktree)?.settings;
        Ok(settings.map(|own| serde_json::json!({ "luve": own })))
    }

    /// Zed's own server for JSON then completes and checks a `luve.jsonc` without `$schema` too.
    fn language_server_additional_workspace_configuration(
        &mut self,
        _id: &LanguageServerId,
        target: &LanguageServerId,
        _worktree: &Worktree,
    ) -> Result<Option<serde_json::Value>> {
        if target.as_ref() != "json-language-server" {
            return Ok(None);
        }
        Ok(Some(serde_json::json!({
            "json": { "schemas": [{ "fileMatch": ["luve.jsonc"], "url": SCHEMA }] }
        })))
    }
}

zed::register_extension!(Luve);
