import type { BuildBody, ProviderName } from "@/api/types";
import { perimeterSet, sameSources } from "@/lib/perimeter";

const RANGE_NAME = /^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$/;

export type SourceValues = {
  mode: "template" | "location";
  template: string;
  location: string;
  provider: "" | ProviderName;
  name: string;
  sets: string;
  /** Perimeter sources to build with. null keeps what the template says. */
  perimeter: string[] | null;
  /** Perimeter of the selected stored template. null when it has none or it is not known. */
  templatePerimeter: string[] | null;
};

export function emptySource(): SourceValues {
  return {
    mode: "template",
    template: "",
    location: "",
    provider: "",
    name: "",
    sets: "",
    perimeter: null,
    templatePerimeter: null,
  };
}

export function sourceProblem(values: SourceValues): string | null {
  if (values.mode === "template" && !values.template) return "Choose a template.";
  if (values.mode === "location" && !values.location.trim()) {
    return "Enter a path on the machine running the API.";
  }
  if (values.templatePerimeter && values.perimeter?.length === 0) {
    return "Add at least one address to the perimeter, or allow anywhere.";
  }
  if (setLines(values.sets).some((line) => !line.includes("="))) {
    return "Each replacement must look like NAME.PATH=VALUE.";
  }
  return nameProblem(values.name);
}

/** Why a range name is refused, or null when it is empty or valid. */
export function nameProblem(value: string): string | null {
  const name = value.trim().toLowerCase();
  if (name && !RANGE_NAME.test(name)) {
    return "Use 1 to 63 characters: a lowercase letter or digit, then lowercase letters, digits, or hyphens.";
  }
  return null;
}

export function toBuildBody(values: SourceValues, localState: boolean): BuildBody {
  const sets = setLines(values.sets);
  const perimeter = values.perimeter;
  if (perimeter && perimeter.length > 0 && !(values.templatePerimeter && sameSources(perimeter, values.templatePerimeter))) {
    sets.push(perimeterSet(perimeter));
  }
  const body: BuildBody = {
    sets,
    local_state: localState,
  };
  if (values.mode === "template") body.template = values.template;
  else body.location = values.location.trim();
  if (values.provider) body.provider = values.provider;
  const name = values.name.trim().toLowerCase();
  if (name) body.name = name;
  return body;
}

function setLines(value: string): string[] {
  return value
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);
}
