import assert from "node:assert/strict";
import { test } from "node:test";
import { addressCity } from "../src/lib/api/pipeline.ts";

test("message templates get the city, never the state and postal code or the whole street", () => {
  assert.equal(addressCity("R. Sabiá, 853 - Universitário, Lajeado - RS, 95914-052"), "Lajeado");
  assert.equal(addressCity("Av. Espanha, 675 - 3º andar - Centro, Arroio dos Ratos - RS, 96740-000, Brasil"), "Arroio dos Ratos");
  assert.equal(addressCity("Av. Heráclito Graça, 406 Centro Fortaleza-CE"), "Fortaleza");
  assert.equal(addressCity("Av. Sertório, 770 - Padre Reus, Gravataí - RS, 94198-500"), "Gravataí");
  assert.equal(addressCity("Avenida Setembrina, Farroupilha, Porto Alegre"), "Porto Alegre");
  assert.equal(addressCity("Porto Alegre"), "Porto Alegre");
  assert.equal(addressCity("Rua Padre Chagas, 300"), "");
  assert.equal(addressCity(""), "");
  assert.equal(addressCity(null), "");
});
