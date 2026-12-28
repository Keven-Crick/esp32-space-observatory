# make test       the checks, on this computer
# make sanitize   the same checks with gcc's address and undefined behaviour sanitizers
# make clean
CC ?= gcc
CFLAGS ?= -O2 -std=c11 -Wall -Wextra -Werror
SANITIZE = -O1 -g -std=c11 -Wall -Wextra -Werror -fsanitize=address,undefined -fno-sanitize-recover=all
SRC = test_cell_reader.c esp32_cell_reader.c

test: build/test_cell_reader
	./build/test_cell_reader
sanitize: build/test_cell_reader_sanitize
	./build/test_cell_reader_sanitize
build/test_cell_reader: $(SRC) esp32_cell_reader.h
	@mkdir -p build
	$(CC) $(CFLAGS) -o $@ $(SRC)
build/test_cell_reader_sanitize: $(SRC) esp32_cell_reader.h
	@mkdir -p build
	$(CC) $(SANITIZE) -o $@ $(SRC)
clean:
	rm -rf build
.PHONY: test sanitize clean
