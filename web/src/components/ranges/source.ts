import type { BuildBody } from "@/api/types";
import { perimeterSet, sameSources } from "@/lib/perimeter";

const RANGE_NAME = /^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$/;

export type SourceValues = {
  /** Name of the template to build. A range is only built from a template. */
  template: string;
  name: string;
  sets: string;
  /** Perimeter sources to build with. null keeps what the template says. */
  perimeter: string[] | null;
  /** Perimeter of the selected stored template. null when it has none or it is not known. */
  templatePerimeter: string[] | null;
};

export function emptySource(): SourceValues {
  return {
    template: "",
    name: "",
    sets: "",
    perimeter: null,
    templatePerimeter: null,
  };
}

export function sourceProblem(values: SourceValues): string | null {
  if (!values.template) return "Choose a template.";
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
    template: values.template,
    sets,
    local_state: localState,
  };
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
