/* win_compat.h - MinGW lacks the C11 CMPLXF macro; provide it for the Windows decoder build.
 * Force-include with: gcc -include win_compat.h ... (see docs/WINDOWS.md). */
#pragma once
#ifdef _WIN32
/* no <complex.h> here: ltedec.c uses I as a plain variable; the macro expands only where complex.h is included */
#ifndef CMPLXF
#if defined(__GNUC__) && !defined(__clang__)
#define CMPLXF(x, y) __builtin_complex((float)(x), (float)(y))
#else
#define CMPLXF(x, y) ((float _Complex)((float)(x) + (float)(y) * I))
#endif
#endif
#endif
