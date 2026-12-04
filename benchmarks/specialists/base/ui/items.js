export function renderItems(response) {
  return response.items.map(item => item.name);
}
