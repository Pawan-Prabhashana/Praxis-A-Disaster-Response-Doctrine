/**
 * Playbook Studio UI state: which mode (builder/compare), the working draft the
 * builder edits, and which playbooks are selected for comparison. Ephemeral;
 * server truth lives in TanStack Query.
 */

import { create } from "zustand";

import type { LeverSet, Playbook } from "@/lib/api";

export type StudioMode = "builder" | "optimize" | "compare";

export const EMPTY_LEVERS: LeverSet = {
  version: 1,
  priority_region_pcodes: [],
  activated_shelter_ids: [],
  evacuation: { at_risk_threshold: 0 },
  resources: { response_teams: 0, boats: 0, allocation: "proportional_to_need" },
  access: { avoid_closed_roads: true },
};

export interface Draft {
  name: string;
  description: string;
  levers: LeverSet;
}

interface DecideState {
  mode: StudioMode;
  /** Scenario the draft belongs to; plans never carry over between scenarios. */
  scenario: string | null;
  editingId: number | null;
  draft: Draft;
  /** Refill shelters whenever the priority set changes. Off for loaded plans, whose own
   * shelter list must survive being opened. */
  autoShelters: boolean;
  compareIds: number[];
  /** Start afresh on another scenario, keeping the open tab. */
  switchScenario: (slug: string, levers: LeverSet) => void;
  /** Drop references to a deleted playbook; its levers stay as an unsaved draft. */
  forget: (id: number) => void;
  setMode: (mode: StudioMode) => void;
  startNew: (levers: LeverSet) => void;
  editPlaybook: (pb: Playbook) => void;
  /** Open an unsaved plan exactly as given (used by the strategy search). */
  openDraft: (draft: Draft) => void;
  setAutoShelters: (on: boolean) => void;
  setDraftName: (name: string) => void;
  setDraftDescription: (description: string) => void;
  setLevers: (levers: LeverSet) => void;
  patchLevers: (patch: Partial<LeverSet>) => void;
  toggleCompare: (id: number) => void;
  clearCompare: () => void;
}

const NEW_DRAFT = (levers: LeverSet): Draft => ({ name: "", description: "", levers });

export const useDecideStore = create<DecideState>((set) => ({
  mode: "builder",
  scenario: null,
  editingId: null,
  draft: NEW_DRAFT(EMPTY_LEVERS),
  autoShelters: true,
  compareIds: [],
  switchScenario: (scenario, levers) =>
    set({
      scenario,
      editingId: null,
      draft: NEW_DRAFT(levers),
      autoShelters: true,
      compareIds: [],
    }),
  forget: (id) =>
    set((s) => ({
      editingId: s.editingId === id ? null : s.editingId,
      compareIds: s.compareIds.filter((x) => x !== id),
    })),
  setMode: (mode) => set({ mode }),
  startNew: (levers) =>
    set({ editingId: null, draft: NEW_DRAFT(levers), autoShelters: true, mode: "builder" }),
  editPlaybook: (pb) =>
    set({
      editingId: pb.id,
      draft: { name: pb.name, description: pb.description ?? "", levers: pb.levers },
      autoShelters: false,
      mode: "builder",
    }),
  openDraft: (draft) => set({ editingId: null, draft, autoShelters: false, mode: "builder" }),
  setAutoShelters: (autoShelters) => set({ autoShelters }),
  setDraftName: (name) => set((s) => ({ draft: { ...s.draft, name } })),
  setDraftDescription: (description) => set((s) => ({ draft: { ...s.draft, description } })),
  setLevers: (levers) => set((s) => ({ draft: { ...s.draft, levers } })),
  patchLevers: (patch) =>
    set((s) => ({ draft: { ...s.draft, levers: { ...s.draft.levers, ...patch } } })),
  toggleCompare: (id) =>
    set((s) => {
      if (s.compareIds.includes(id)) {
        return { compareIds: s.compareIds.filter((x) => x !== id) };
      }
      if (s.compareIds.length >= 3) return s; // compare at most 3
      return { compareIds: [...s.compareIds, id] };
    }),
  clearCompare: () => set({ compareIds: [] }),
}));
