package gobfix_test

import (
	"bytes"
	"encoding/gob"
	"errors"
	"fmt"
	"io"
	"reflect"
	"strings"
	"testing"
)

type namedByte uint8
type namedBytes []byte
type namedElementBytes []namedByte

// The optimized byte path must accept every slice whose element kind is Uint8,
// including types that cannot be converted to []byte by ordinary Go syntax.
func TestGobByteSliceTypes(t *testing.T) {
	types := []reflect.Type{
		reflect.TypeOf([]byte(nil)),
		reflect.TypeOf(namedBytes(nil)),
		reflect.TypeOf([]namedByte(nil)),
		reflect.TypeOf(namedElementBytes(nil)),
	}
	for _, typ := range types {
		for _, size := range []int{0, 1, 16, 257} {
			want := make([]byte, size)
			for i := range want {
				want[i] = byte(i * 37)
			}
			var wire bytes.Buffer
			if err := gob.NewEncoder(&wire).Encode(want); err != nil {
				t.Fatal(err)
			}
			for _, destination := range []string{"nil", "undersized", "reusable"} {
				t.Run(fmt.Sprintf("%s/%d/%s", typ, size, destination), func(t *testing.T) {
					checkGobByteSliceDestination(t, typ, wire.Bytes(), want, destination)
				})
			}
		}
	}
}

func checkGobByteSliceDestination(t *testing.T, typ reflect.Type, wire, want []byte, destination string) {
	t.Helper()
	size := len(want)
	out := reflect.New(typ)
	switch destination {
	case "undersized":
		out.Elem().Set(reflect.MakeSlice(typ, 1, 1))
	case "reusable":
		out.Elem().Set(reflect.MakeSlice(typ, size+8, size+8))
	}
	oldPointer := out.Elem().Pointer()
	oldCapacity := out.Elem().Cap()
	if err := gob.NewDecoder(bytes.NewReader(wire)).Decode(out.Interface()); err != nil {
		t.Fatal(err)
	}
	got := out.Elem()
	if got.Type() != typ || !bytes.Equal(got.Bytes(), want) {
		t.Fatalf("decoded type %s, len %d; wanted type %s, len %d with identical bytes", got.Type(), got.Len(), typ, len(want))
	}
	if size > 0 && oldCapacity >= size && got.Pointer() != oldPointer {
		t.Fatal("decode replaced a destination with sufficient capacity")
	}
}

// Cross the saferio 10 MiB allocation boundary with a named element type.
// This exercises the incremental Grow path retained by the optimization.
func TestGobByteSliceLargeNamed(t *testing.T) {
	const size = (10 << 20) + 17
	want := make(namedElementBytes, size)
	for i := range want {
		want[i] = namedByte(i * 37)
	}
	var wire bytes.Buffer
	if err := gob.NewEncoder(&wire).Encode(want); err != nil {
		t.Fatal(err)
	}
	var got namedElementBytes
	if err := gob.NewDecoder(bytes.NewReader(wire.Bytes())).Decode(&got); err != nil {
		t.Fatal(err)
	}
	if len(got) != len(want) {
		t.Fatalf("length = %d, want %d", len(got), len(want))
	}
	for i := range want {
		if got[i] != want[i] {
			t.Fatalf("byte %d = %d, want %d", i, got[i], want[i])
		}
	}
}

// A claimed byte length greater than the remaining message must fail before
// destination allocation. These are valid gob single-message envelopes (type 5)
// with invalid byte-slice lengths, so this tests getLength rather than EOF alone.
func TestGobByteSliceRejectsInvalidLengths(t *testing.T) {
	tests := [][]byte{
		{3, 10, 0, 17},
		{11, 10, 0, 248, 127, 255, 255, 255, 255, 255, 255, 255},
	}
	for i, wire := range tests {
		t.Run(fmt.Sprint(i), func(t *testing.T) {
			var got namedElementBytes
			err := gob.NewDecoder(bytes.NewReader(wire)).Decode(&got)
			if err == nil {
				t.Fatal("accepted a byte length beyond the available data")
			}
			if !strings.Contains(err.Error(), "slice length") {
				t.Fatalf("error = %v, want the byte-slice length validation error", err)
			}
			if got != nil {
				t.Fatalf("allocated a destination for an invalid byte length: len %d, cap %d", len(got), cap(got))
			}
		})
	}
}

func TestGobByteSliceRejectsTruncation(t *testing.T) {
	var wire bytes.Buffer
	if err := gob.NewEncoder(&wire).Encode([]byte("a complete byte slice")); err != nil {
		t.Fatal(err)
	}
	for _, size := range []int{1, wire.Len() - 1} {
		t.Run(fmt.Sprint(size), func(t *testing.T) {
			var got namedElementBytes
			err := gob.NewDecoder(bytes.NewReader(wire.Bytes()[:size])).Decode(&got)
			if !errors.Is(err, io.ErrUnexpectedEOF) {
				t.Fatalf("error = %v, want unexpected EOF", err)
			}
			if got != nil {
				t.Fatalf("allocated a destination for a truncated message: len %d, cap %d", len(got), cap(got))
			}
		})
	}
}
