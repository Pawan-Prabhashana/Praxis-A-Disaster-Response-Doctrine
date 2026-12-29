import { beforeEach, describe, expect, it } from "vitest";

import { EMPTY_LEVERS, useDecideStore } from "@/features/decide/store";

function reset() {
  useDecideStore.setState({
    mode: "builder",
    editingId: null,
    draft: { name: "", description: "", levers: EMPTY_LEVERS },
    autoShelters: true,
    compareIds: [],
  });
}

describe("useDecideStore", () => {
  beforeEach(reset);

  it("patchLevers merges into the draft lever set (shaping the score request)", () => {
    useDecideStore.getState().patchLevers({ priority_region_pcodes: ["LK11", "LK13"] });
    useDecideStore.getState().patchLevers({
      resources: { response_teams: 10, boats: 4, allocation: "even" },
    });
    const levers = useDecideStore.getState().draft.levers;
    expect(levers.priority_region_pcodes).toEqual(["LK11", "LK13"]);
    expect(levers.resources.response_teams).toBe(10);
    // untouched levers are preserved
    expect(levers.access.avoid_closed_roads).toBe(true);
  });

  it("keeps a loaded plan's own shelters and only refills them for a new plan", () => {
    const levers = { ...EMPTY_LEVERS, activated_shelter_ids: [7, 9] };
    useDecideStore.getState().openDraft({ name: "Found", description: "", levers });
    expect(useDecideStore.getState().autoShelters).toBe(false);
    expect(useDecideStore.getState().draft.levers.activated_shelter_ids).toEqual([7, 9]);
    useDecideStore.getState().startNew(EMPTY_LEVERS);
    expect(useDecideStore.getState().autoShelters).toBe(true);
  });

  it("drops the old scenario's plan and comparison when the scenario changes", () => {
    useDecideStore.setState({ scenario: "a", mode: "compare", editingId: 4, compareIds: [4, 5] });
    useDecideStore.getState().switchScenario("b", EMPTY_LEVERS);
    const s = useDecideStore.getState();
    expect([s.scenario, s.editingId, s.compareIds, s.mode]).toEqual(["b", null, [], "compare"]);
  });

  it("forgets a deleted playbook but keeps its levers as a draft", () => {
    const levers = { ...EMPTY_LEVERS, priority_region_pcodes: ["LK21"] };
    useDecideStore.setState({
      editingId: 4,
      compareIds: [4, 5],
      draft: { name: "x", description: "", levers },
    });
    useDecideStore.getState().forget(4);
    expect(useDecideStore.getState().editingId).toBeNull();
    expect(useDecideStore.getState().compareIds).toEqual([5]);
    expect(useDecideStore.getState().draft.levers).toEqual(levers);
  });

  it("toggleCompare adds/removes and caps the selection at three", () => {
    const { toggleCompare } = useDecideStore.getState();
    toggleCompare(1);
    toggleCompare(2);
    toggleCompare(3);
    toggleCompare(4); // ignored — cap of 3
    expect(useDecideStore.getState().compareIds).toEqual([1, 2, 3]);
    toggleCompare(2); // remove
    expect(useDecideStore.getState().compareIds).toEqual([1, 3]);
  });
});
