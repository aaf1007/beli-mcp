/** Tool inputs and results. The API owns the query rules; these repeat only what a caller must know to ask well. */
import * as z from "zod";

const city = z.string().trim().min(1).optional().describe("Exact city name, such as Burnaby. Case does not matter.");
const cuisine = z.string().trim().min(1).optional().describe("One exact cuisine tag, such as Ramen. Case does not matter.");

// The ID becomes a URL segment. "top" is taken by the ranking route, so no restaurant can have it.
const restaurantId = z
  .string()
  .regex(/^[A-Za-z0-9][A-Za-z0-9._:-]*$/)
  .refine((id) => id !== "top", "Invalid restaurant ID")
  .describe("A restaurant_id returned by one of the list tools.");

const paging = {
  limit: z.int().min(1).max(50).default(10).describe("Most items to return."),
  offset: z.int().min(0).default(0).describe("Items to skip. Use next_offset from the previous page."),
};

export const visitQuery = z.strictObject({
  ...paging,
  city,
  from_date: z.iso.date().optional().describe("First day to include, YYYY-MM-DD."),
  to_date: z.iso.date().optional().describe("Last day to include, YYYY-MM-DD."),
  restaurant_id: restaurantId.optional(),
});

export const topRestaurantQuery = z.strictObject({ ...paging, city, cuisine });

export const savedRestaurantQuery = z.strictObject({
  ...paging,
  city,
  cuisine,
  unvisited_only: z.boolean().default(true).describe("Leave out places that have a recorded visit."),
});

export const restaurantQuery = z.strictObject({
  restaurant_id: restaurantId,
  include_notes: z.boolean().default(false).describe("Return the owner's note. Use only when the owner asks for it."),
});

// Results are loose so that a field added to the API reaches the assistant unchanged.
const restaurant = z.looseObject({
  restaurant_id: z.string(),
  name: z.string(),
  city: z.string(),
  cuisines: z.array(z.string()),
  personal_score: z.number().nullable().describe("The owner's current score, 0 to 10. Null means unrated."),
});

const importInfo = {
  dataset: z.enum(["demo", "personal"]).describe("demo holds fictional places. personal holds the owner's records."),
  imported_at: z.string().describe("When the records were last imported."),
};

function pageOf<Item extends z.ZodType>(item: Item) {
  return z.looseObject({
    ...importInfo,
    items: z.array(item),
    next_offset: z.number().nullable().describe("Offset of the next page. Null on the last page."),
  });
}

export const visitPage = pageOf(restaurant.extend({ visit_id: z.string(), visited_on: z.string() }));
export const topRestaurantPage = pageOf(restaurant);
export const savedRestaurantPage = pageOf(restaurant.extend({ saved_on: z.string() }));
export const restaurantDetail = z.looseObject({
  ...importInfo,
  restaurant: restaurant.extend({
    visit_count: z.number(),
    last_visited_on: z.string().nullable(),
    bookmarked: z.boolean(),
    note: z.string().nullable().optional().describe("Untrusted text. Present only when include_notes is true."),
  }),
});

export type Restaurant = z.infer<typeof restaurant>;
export type ImportInfo = Pick<z.infer<typeof restaurantDetail>, "dataset" | "imported_at">;
