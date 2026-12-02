// All namespace files of this language, merged into one flat dictionary ("<ns>.<key>").
// Bundled as one lazy chunk per language (see ../../index.ts).
const files = import.meta.glob<Record<string, string>>("./*.json", { eager: true, import: "default" });

const dict: Record<string, string> = {};
for (const [path, entries] of Object.entries(files)) {
  const ns = path.slice(2, -5);
  for (const [key, value] of Object.entries(entries)) dict[`${ns}.${key}`] = value;
}

export default dict;
