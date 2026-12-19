// Which of this Runway's categories a place Apple Maps found is in, for Which card?'s store lookup. Apple names each
// point of interest's kind (PointOfInterestCategory: "Restaurant", "FoodMarket", ...); the table below gives, for each
// kind, the category names it goes by, the most specific first. A place takes the first of your categories whose name
// is one of those (capitals aside), a subcategory before a top-level one, so "Hotels" under Travel wins over Travel.
// A kind the table doesn't know, or one none of your categories is named for, is ranked at base rates ("Anything").
import type { Component } from "svelte";
import BedDouble from "@lucide/svelte/icons/bed-double";
import Coffee from "@lucide/svelte/icons/coffee";
import Fuel from "@lucide/svelte/icons/fuel";
import MapPin from "@lucide/svelte/icons/map-pin";
import Pill from "@lucide/svelte/icons/pill";
import PlugZap from "@lucide/svelte/icons/plug-zap";
import ShoppingBag from "@lucide/svelte/icons/shopping-bag";
import ShoppingCart from "@lucide/svelte/icons/shopping-cart";
import UtensilsCrossed from "@lucide/svelte/icons/utensils-crossed";

const DINING = ["restaurants", "dining", "dining out", "eating out", "food & dining"];
const GROCERIES = ["groceries", "grocery", "supermarket", "supermarkets", "food & groceries"];
const GAS = ["gas", "gas & fuel", "fuel", "gas stations", "auto & gas"];
const TRAVEL = ["travel"];
const ENTERTAINMENT = ["entertainment"];

/** Apple's point-of-interest kind → the category names it goes by, most specific first. */
export const PLACE_CATEGORIES: Record<string, string[]> = {
  Restaurant: DINING,
  Cafe: DINING,
  Bakery: DINING,
  Brewery: ["bars", "alcohol & bars", ...DINING],
  Winery: ["bars", "alcohol & bars", ...DINING],
  Distillery: ["bars", "alcohol & bars", ...DINING],
  Nightlife: ["bars", "alcohol & bars", "nightlife", ...ENTERTAINMENT],
  FoodMarket: GROCERIES,
  GasStation: GAS,
  EVCharger: ["ev charging", "charging", ...GAS],
  Hotel: ["hotels", "lodging", ...TRAVEL],
  Airport: ["flights", "airfare", "air travel", ...TRAVEL],
  CarRental: ["car rental", "rental cars", ...TRAVEL],
  Campground: ["camping", ...TRAVEL],
  RVPark: ["camping", ...TRAVEL],
  Pharmacy: ["pharmacy", "drugstore", "drugstores"],
  Hospital: ["medical", "healthcare", "health"],
  Parking: ["parking", "parking & tolls"],
  PublicTransport: ["public transit", "transit", "public transportation"],
  Store: ["shopping"],
  FitnessCenter: ["gym", "fitness", "health & fitness"],
  Laundry: ["laundry", "dry cleaning"],
  Beauty: ["beauty", "personal care"],
  Spa: ["spa", "beauty", "personal care"],
  MovieTheater: ["movies", ...ENTERTAINMENT],
  Theater: ["theater", ...ENTERTAINMENT],
  MusicVenue: ["concerts", "music", ...ENTERTAINMENT],
  Museum: ENTERTAINMENT,
  Zoo: ENTERTAINMENT,
  Aquarium: ENTERTAINMENT,
  AmusementPark: ENTERTAINMENT,
  Stadium: ["sports", ...ENTERTAINMENT],
  Bowling: ENTERTAINMENT,
  MiniGolf: ENTERTAINMENT,
  PostOffice: ["shipping", "postage"],
  MailAndShipping: ["shipping", "postage"],
};

/** The icon a place's row wears in Which card?, by its kind (a pin for any other). */
const ICONS: Record<string, Component<{ class?: string; "aria-hidden"?: "true" }>> = {
  Restaurant: UtensilsCrossed, Cafe: Coffee, Bakery: Coffee, FoodMarket: ShoppingCart, GasStation: Fuel, EVCharger: PlugZap,
  Hotel: BedDouble, Pharmacy: Pill, Store: ShoppingBag,
};
export const placeIcon = (kind: string | null | undefined) => (kind && ICONS[kind]) || MapPin;

interface Cat { name: string; parent?: string | null; is_transfer?: boolean | number; is_income?: boolean | number }

/** The category a place of this kind is in among `categories` (yours, in any order), or null (base rates). Only
 *  spending categories count: never a transfer or income. */
export function placeCategory(kind: string | null | undefined, categories: readonly Cat[]): string | null {
  const names = (kind && Object.hasOwn(PLACE_CATEGORIES, kind) ? PLACE_CATEGORIES[kind] : []);
  if (!names.length) return null;
  const rank = (c: Cat) => names.indexOf(c.name.trim().toLowerCase());
  const found = categories.filter((c) => !c.is_transfer && !c.is_income && rank(c) >= 0)
    .sort((a, b) => Number(!a.parent) - Number(!b.parent) || rank(a) - rank(b));
  return found[0]?.name ?? null;
}
