export type Brief = {
  roomType: string | null; functions: string[]; description: string; style: string[]; colors: string[];
  avoid: string[]; keep: string[]; mustHave: string[]; budget: number | null;
  intensity: string; rental: boolean;
};
export type Photo = { id: string; path: string; kind: "room" | "progress" };
export type Direction = {
  id: string; name: string; summary: string; layout?: string; rationale: string;
  palette: { name: string; hex: string }[]; materials: string[];
  focalPoint?: string; pieces?: string[]; lighting?: string; walls?: string; styling?: string; estimatedCost?: number;
  moves: { title: string; rationale: string }[];
  evidence?: { id: string; title: string; source: string; content: string }[];
};
export type Render = {
  id: string; photoId: string; directionId: string; kind: "inspiration" | "shoppable"; path: string; revisionNote: string | null;
  critique: { pass: boolean; issues: string[]; structure?: number; designQuality?: number | null; productFidelity?: number | null; briefFit?: number } | null;
};
export type Task = { id: string; title: string; detail: string; phase: string; done: boolean; minutes?: number | null; dependsOn?: string[]; productId?: string | null };
export type Project = {
  id: string; name: string; photos: Photo[]; brief: Brief | null;
  room: { summary: string; confirmed: boolean; bedSize: string; roomType: string;
    functions?: string[]; dimensions?: { widthCm: number | null; lengthCm: number | null };
    lighting?: { colorTemp: string; natural: string; artificial: string }; confidence?: number;
    furniture?: { name: string; color: string; material: string; keep: boolean | null }[];
    personalItems?: string[]; architecture?: string[]; opportunities?: string[]; constraints?: string[];
    questions: { id: string; question: string; answer: string | null }[] } | null;
  directions: Direction[]; selectedDirectionId: string | null; renders: Render[]; chosenRenderId: string | null;
  shoppingList: { total: number; budget: number | null; warnings: string[]; breakdown?: { category: string; amount: number }[];
    lines: { productId: string; qty: number; lineTotal: number; placement: string; why: string; impact?: string;
      product: { name: string; type: string; size: string; retailer: string; category?: string; fit?: { score: number; reason: string } | null; url: string; image: string } }[] } | null;
  tasks: Task[]; messages: { id: string; role: string; runId?: string | null; text: string }[];
  pending: { id: string; kind: string; question: string; options: string[] } | null;
  running: boolean; autopilot: boolean; stale: string[]; goal: { met: boolean; gaps: string[]; checks?: { name: string; ok: boolean; detail: string; optional: boolean }[] };
  runs?: { id: string; status: string }[];
};
export type ProjectSummary = { id: string; name: string; cover: string | null; phase: string; updatedAt?: string; total?: number | null; budget?: number | null; tasks?: { done: number; total: number } };
export type RunEvent = { seq: number; runId: string; durationMs?: number | null; type: string; tool: string | null; summary: string; ok: boolean | null };
