CREATE TABLE branches (branch_id INTEGER PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE loans (loan_id INTEGER PRIMARY KEY, branch_id INTEGER REFERENCES branches(branch_id), book_title TEXT NOT NULL, returned_on TEXT);
INSERT INTO branches VALUES (1,'Riverside'),(2,'Harbor'),(3,'Park');
INSERT INTO loans VALUES (1,1,'A Room of Her Own',NULL),(2,1,'Birds in Flight',NULL),(3,1,'East of the Lake','2026-03-10'),(4,2,'The Old Mill',NULL),(5,2,'River Cities','2026-03-08'),(6,3,'Long Island Walks','2026-03-07');
