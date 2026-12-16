// A favorite dragged from the row vacates its old slot before insertion.
// Centers and pointer are coordinates on the same axis in the dock actor.
export function favoriteDropPosition(centers, pointer, sourceIndex = -1) {
    const slot = centers.filter(center => center < pointer).length;
    return sourceIndex >= 0 && slot > sourceIndex ? slot - 1 : slot;
}
