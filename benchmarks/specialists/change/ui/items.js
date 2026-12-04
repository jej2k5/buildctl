export function renderItems(response) {
  return response.items
    .filter(item => item.archived)
    .map(item => item.name);
}
