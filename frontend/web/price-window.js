// Clamp the whole visible range in tick units, keeping all available rows.
function priceWindow(book, anchor, tick, half) {
  const low = book?.lower > tick ? Math.ceil(book.lower / tick - 1e-8) : 0;
  const high = book?.upper > 0 ? Math.floor(book.upper / tick + 1e-8) : Infinity;
  const count = Math.max(0, Math.min(2 * half + 1, high - low + 1));
  const top = Math.min(high, Math.max(low + count - 1, Math.round(anchor / tick) + half));
  const at = i => +((top - i) * tick).toFixed(8);
  return {top: at(0), center: at(Math.floor(count / 2)), count, at};
}
