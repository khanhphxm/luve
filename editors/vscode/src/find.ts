import * as path from "node:path";

/** What the search may look at. */
export interface Machine {
  env: Record<string, string | undefined>;
  home: string;
  windows: boolean;
  isProgram(file: string): boolean;
  /** `undefined` if there is no such file. */
  read(file: string): string | undefined;
}

export interface Program {
  program: string;
  /** Where the choice was made. */
  from: string;
}

export interface Missing {
  /** What is wrong, for the user. */
  missing: string;
  /** A directory in which `rokit install` would help. */
  install?: string;
}

/**
 * The `luve` to start: the one that the setting names, or else the one that a `rokit.toml` names in one of
 * `folders` or above it, or else the first on `PATH`. A choice that cannot be used is never passed over,
 * as another version could report other problems than the project expects.
 */
export function findLuve(setting: string, folders: readonly string[], machine: Machine): Program | Missing {
  if (setting.trim() !== "") {
    const program = path.resolve(folders[0] ?? machine.home, setting.trim().replace(/^~(?=$|[\\/])/, () => machine.home));
    return machine.isProgram(program)
      ? { program, from: "the setting luve.path" }
      : { missing: `The setting luve.path names ${program}, which is not a program.` };
  }
  for (const folder of folders) {
    const found = fromRokit(folder, machine);
    if (found) return found;
  }
  const name = machine.windows ? "luve.exe" : "luve";
  for (const directory of (machine.env.PATH ?? machine.env.Path ?? "").split(path.delimiter)) {
    // A relative entry would let the workspace choose the program.
    if (path.isAbsolute(directory) && machine.isProgram(path.join(directory, name))) {
      return { program: path.join(directory, name), from: "PATH" };
    }
  }
  return { missing: "luve is not installed, or not on your PATH." };
}

/** Rokit's own command is passed by, as it looks at the directory that it runs in, which is not that of every file. */
function fromRokit(folder: string, machine: Machine): Program | Missing | undefined {
  for (let directory = folder; ; directory = path.dirname(directory)) {
    const manifest = path.join(directory, "rokit.toml");
    const tool = /^[ \t]*["']?luve["']?[ \t]*=[ \t]*["']([\w.-]+)\/([\w.-]+)@([\w.+-]+)["']/m.exec(machine.read(manifest) ?? "");
    if (tool) {
      const [, author = "", name = "", version = ""] = tool;
      const file = name.toLowerCase();
      const root = machine.env.ROKIT_ROOT || path.join(machine.home, ".rokit");
      const program = path.join(root, "tool-storage", author.toLowerCase(), file, version, machine.windows ? `${file}.exe` : file);
      return machine.isProgram(program)
        ? { program, from: manifest }
        : { missing: `${manifest} asks for luve ${version}, which is not installed.`, install: directory };
    }
    if (path.dirname(directory) === directory) return undefined;
  }
}
