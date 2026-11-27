// These three levels are fixed at link time so a released seat is self-contained.
extern const int islandWater = ISLAND_WATER;
extern const int islandExplore = ISLAND_EXPLORE;
extern const int islandPursuit = ISLAND_PURSUIT;
#ifdef ISLAND_COMMIT
extern const int islandCommit = ISLAND_COMMIT;
#else
extern const int islandCommit = 0;
#endif
