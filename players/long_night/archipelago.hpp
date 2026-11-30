#pragma once

// Linked into each standalone seat. Zero selects the incumbent's setting.
namespace archipelago {
extern const int initiative, bearing, finish;
#ifdef KUANSONG_HANDOVER_207
extern const int wall_information;
#endif
#ifdef KUANSONG_CONTACT_207
extern const int contact_percent;
#endif
}
