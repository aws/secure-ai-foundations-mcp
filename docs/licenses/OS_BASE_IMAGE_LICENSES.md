# OS / Base-Image Package License Inventory

**Scope:** Operating-system and base-image packages shipped in the container
runtime — the `public.ecr.aws/docker/library/python:3.13-slim` base plus the `apt-get install
curl git` edge in `Dockerfile`. This is the shipped runtime/base-image
package graph. Python `uv.lock` dependencies are covered separately in
[`THIRD-PARTY-NOTICE.md`](../../THIRD-PARTY-NOTICE.md); the two reports together cover the full shipped image.

**Generated:** 2026-09-16 · `dpkg-query` + Debian copyright files, inside a
container reproducing the shipped OS layers.
**Package count:** 120 OS packages.

## Policy posture

These are **standalone operating-system tools** present in the base image under
their own licenses (mere aggregation), **not** libraries linked or bundled into
the first-party Python solution. GPL/copyleft-licensed OS utilities (e.g. `git`,
`bash`, `coreutils`) are distributed unmodified as separate executables, which
does not create a derivative work of, or impose copyleft obligations on, this
project. The copyleft-**deny** gate (`license-check` in `.pre-commit-config.yaml`)
therefore applies to the Python link/bundle closure, where linking risk is real —
not to this mere-aggregation OS graph, which is inventoried here for completeness.

## Package inventory

| Package | Version | License(s) |
|---------|---------|------------|
| adduser | 3.152 | GPL-2+ |
| apt | 3.0.3 | BSD-3-clause,Expat,GPL-2,GPL-2+,GPL-2+ and curl,curl |
| base-files | 13.8+deb13u6 | GPL-2+,verbatim |
| base-passwd | 3.6.7 | GPL-2,public-domain |
| bash | 5.2.37-2+b9 | BSD-4-clause-UC,BSD-4-clause-UC and MIT-like,GFDL-NIV-1.3,GPL-2+,GPL-3+,GPL-3+ with Bison exception,Latex2e,MIT-like,permissive |
| bsdutils | 1:2.41.5-0+deb13u1 | BSD-2-clause,BSD-3-clause,BSD-4-clause,BSLA,Expat,GPL-2,GPL-2+,GPL-3+,ISC,LGPL,LGPL-2+,LGPL-2.1+,LGPL-3+,public-domain |
| ca-certificates | 20250419 | GPL-2+,MPL-2.0 |
| coreutils | 9.7-3 | BSD-4-clause-UC,FSFULLR,GFDL-NIV-1.3,GPL-3+,GPL-3+ and BSD-4-clause-UC,GPL-3+ and ISC,ISC |
| curl | 8.14.1-2+deb13u5 | BSD-3-Clause,BSD-3-clause,BSD-4-Clause-UC,FSFULLR,GPL-2+ with Autoconf-data exception,GPL-2+ with Libtool exception,GPL-3+ with Autoconf-data exception,ISC,OLDAP-2.8,X11,curl,curl and ISC |
| dash | 0.5.12-12 | BSD-3-Clause,BSD-3-clause,GPL-2+,public-domain |
| debconf | 1.5.91 | BSD-2-clause |
| debian-archive-keyring | 2025.1 | see-copyright-file |
| debianutils | 5.23.2 | GPL-2+,SMAIL-GPL,public-domain |
| diffutils | 1:3.10-4 | FSFAP,FSFULLR,GFDL-NIV-1.3,GPL-2+,GPL-3+,GPL-3+ and FSFULLR,GPL-3+ with autoconf exception,GPL-3+ with texinfo exception,LGPL-2.0+,LGPL-2.1+,LGPL-3.0+,LGPL-3.0+ or GPL-2+,X11,public-domain |
| dpkg | 1.22.22 | GPL-2+,public-domain-s-s-d |
| findutils | 4.10.0-3 | BSD-3-clause,BSD-3-clause or GPL-3+,BSD-3-clause or LGPL-2.1+,BSD-3-clause or LGPL-3+,FSFAP,FSFULLR,FSFULLR or GPL or LGPL,GFDL-NIV-1.3+,GFDL-NIV-1.3+ or GFDL-NIV-1.3+,GPL,GPL with automake exception,GPL-2+,GPL-2+ with Autoconf-data exception,GPL-3+,GPL-3+ with Autoconf-data exception,GPL-3+ with Bison-2.2 exception,ISC,ISC or LGPL-2.1+,LGPL,LGPL-2+,LGPL-2.1+,LGPL-3,LGPL-3+,X11,public-domain |
| gcc-14-base | 14.2.0-19 | GPL-2,GPL-3,GPL-3.0,GPL-3.0.,ISC,LGPL-2.1,LGPL-2.1.,MIT,Zlib |
| git | 1:2.47.3-0+deb13u1 | Apache-2.0,BSD-3-clause,Boost,EDL-1.0,Expat,GPL-1+ or Artistic-1,GPL-2,GPL-2+,ISC,LGPL-2+,LGPL-2.1+,Zlib,dlmalloc,mingw-runtime |
| git-man | 1:2.47.3-0+deb13u1 | Apache-2.0,BSD-3-clause,Boost,EDL-1.0,Expat,GPL-1+ or Artistic-1,GPL-2,GPL-2+,ISC,LGPL-2+,LGPL-2.1+,Zlib,dlmalloc,mingw-runtime |
| grep | 3.11-4+b1 | GPL-3+ |
| gzip | 1.13-1 | FSF-manpages,GFDL-1.3+-no-invariant,GPL-3+ |
| hostname | 3.25 | GPL-2 |
| init-system-helpers | 1.69~deb13u1 | BSD-3-clause,GPL-2+ |
| libacl1 | 2.3.2-2+b1 | GPL-2+,LGPL-2+ |
| libapt-pkg7.0 | 3.0.3 | BSD-3-clause,Expat,GPL-2,GPL-2+,GPL-2+ and curl,curl |
| libattr1 | 1:2.5.2-3 | GPL-2+,LGPL-2+ |
| libaudit-common | 1:4.0.2-2 | GPL-2,LGPL-2.1 |
| libaudit1 | 1:4.0.2-2+b2 | GPL-2,LGPL-2.1 |
| libblkid1 | 2.41.5-0+deb13u1 | BSD-2-clause,BSD-3-clause,BSD-4-clause,BSLA,Expat,GPL-2,GPL-2+,GPL-3+,ISC,LGPL,LGPL-2+,LGPL-2.1+,LGPL-3+,public-domain |
| libbrotli1 | 1.1.0-2+b7 | MIT |
| libbsd0 | 0.12.2-2 | BSD-2-clause,BSD-2-clause-NetBSD,BSD-2-clause-author,BSD-2-clause-verbatim,BSD-3-clause,BSD-3-clause-John-Birrell,BSD-3-clause-Regents,BSD-3-clause-Regents and BSD-2-clause-NetBSD,BSD-3-clause-author,BSD-5-clause-Peter-Wemm,Beerware,Expat,ISC,ISC-Original,public-domain |
| libbz2-1.0 | 1.0.8-6 | BSD-variant,GPL-2 |
| libc-bin | 2.41-12+deb13u3 | BSD-2-clause,BSD-2-clause or GPL-2,BSD-3-clause-Berkeley,BSD-3-clause-Berkeley and BSD-3-clause-WIDE,BSD-3-clause-Berkeley and DEC,BSD-3-clause-Berkeley and DEC and IBM and ISC,BSD-3-clause-Berkeley and DEC and ISC,BSD-3-clause-Berkeley and DEC and ISC and LGPL-2.1+,BSD-3-clause-Berkeley and DEC and LGPL-2.1+,BSD-3-clause-Berkeley and ISC,BSD-3-clause-Berkeley and LGPL-2.1+,BSD-3-clause-Berkeley and LGPL-2.1+ and Univ-Coimbra,BSD-3-clause-Carnegie,BSD-3-clause-Oracle,BSD-3-clause-WIDE,BSD-like-Spencer,BSL-1.0,CORE-MATH,Carnegie,Carnegie and LGPL-2.1+,DEC,FSFAP,GPL-2,GPL-2+,GPL-2+-with-link-exception,GPL-3+,IBM,IBM and ISC,ISC,ISC and LGPL-2.1+,Inner-Net,Inner-Net and LGPL-2.1+,LGPL-2+,LGPL-2.1+,LGPL-2.1+ and GPL-2,LGPL-2.1+ and SunPro,LGPL-2.1+-with-link-exception,LGPL-3+,MIT-like-Lord,PCRE,SunPro,Unicode-DFS-2016,Univ-Coimbra,public-domain |
| libc6 | 2.41-12+deb13u3 | BSD-2-clause,BSD-2-clause or GPL-2,BSD-3-clause-Berkeley,BSD-3-clause-Berkeley and BSD-3-clause-WIDE,BSD-3-clause-Berkeley and DEC,BSD-3-clause-Berkeley and DEC and IBM and ISC,BSD-3-clause-Berkeley and DEC and ISC,BSD-3-clause-Berkeley and DEC and ISC and LGPL-2.1+,BSD-3-clause-Berkeley and DEC and LGPL-2.1+,BSD-3-clause-Berkeley and ISC,BSD-3-clause-Berkeley and LGPL-2.1+,BSD-3-clause-Berkeley and LGPL-2.1+ and Univ-Coimbra,BSD-3-clause-Carnegie,BSD-3-clause-Oracle,BSD-3-clause-WIDE,BSD-like-Spencer,BSL-1.0,CORE-MATH,Carnegie,Carnegie and LGPL-2.1+,DEC,FSFAP,GPL-2,GPL-2+,GPL-2+-with-link-exception,GPL-3+,IBM,IBM and ISC,ISC,ISC and LGPL-2.1+,Inner-Net,Inner-Net and LGPL-2.1+,LGPL-2+,LGPL-2.1+,LGPL-2.1+ and GPL-2,LGPL-2.1+ and SunPro,LGPL-2.1+-with-link-exception,LGPL-3+,MIT-like-Lord,PCRE,SunPro,Unicode-DFS-2016,Univ-Coimbra,public-domain |
| libcap-ng0 | 0.8.5-4+b1 | GPL-2+,GPL-3,LGPL-2.1+ |
| libcap2 | 1:2.75-10+deb13u1+b1 | BSD-3-clause,BSD-3-clause or GPL-2,BSD-3-clause or GPL-2+,GPL-2,GPL-2+ |
| libcom-err2 | 1.47.2-3+b12 | 0BSD,Apache-2,BSD-3-Clause,BSD-3-Clause-Variant,BSD-4-Clause-CMU,Expat,GPL or MIT-US-export,GPL-2,GPL-2+,GPL-2+ with Texinfo exception,ISC,Kazlib,LGPL-2,Latex2e |
| libcrypt1 | 1:4.4.38-1 | see-copyright-file |
| libcurl3t64-gnutls | 8.14.1-2+deb13u5 | BSD-3-Clause,BSD-3-clause,BSD-4-Clause-UC,FSFULLR,GPL-2+ with Autoconf-data exception,GPL-2+ with Libtool exception,GPL-3+ with Autoconf-data exception,ISC,OLDAP-2.8,X11,curl,curl and ISC |
| libcurl4t64 | 8.14.1-2+deb13u5 | BSD-3-Clause,BSD-3-clause,BSD-4-Clause-UC,FSFULLR,GPL-2+ with Autoconf-data exception,GPL-2+ with Libtool exception,GPL-3+ with Autoconf-data exception,ISC,OLDAP-2.8,X11,curl,curl and ISC |
| libdb5.3t64 | 5.3.28+dfsg2-9 | Artistic or BSD-3-clause,BSD-3-clause,BSD-3-clause-fjord,GPL,GPL or Artistic,GPL-3,MIT-old,Ms-PL,Sleepycat,Sleepycat and BSD-3-clause,TCL-like,X11,zlib |
| libdebconfclient0 | 0.280 | BSD-2-Clause,BSD-2-clause,GPL-2+ |
| liberror-perl | 0.17030-1 | Artistic,Artistic or GPL-1+,GPL-1+,MIT/X11 |
| libexpat1 | 2.8.3-1~deb13u1 | MIT |
| libffi8 | 3.4.8-2 | Expat,GPL,GPL-2+,GPL-3+,MPL-1.1 or GPL-2+ or LGPL-2.1+,X11,public-domain |
| libgcc-s1 | 14.2.0-19 | GPL-2,GPL-3,GPL-3.0,GPL-3.0.,ISC,LGPL-2.1,LGPL-2.1.,MIT,Zlib |
| libgdbm-compat4t64 | 1.24-2 | GFDL-NIV-1.3+,GPL-2+,GPL-3+ |
| libgdbm6t64 | 1.24-2 | GFDL-NIV-1.3+,GPL-2+,GPL-3+ |
| libgmp10 | 2:6.3.0+dfsg-3 | GPL-2+,GPL-2+ or LGPL-3+,GPL-3+,GPL-3+ with Bison exception,LGPL-3+ |
| libgnutls30t64 | 3.8.9-3+deb13u4 | ,Apache-2.0,BSD-3-Clause,CC0 license,Expat,FSFAP,GPLv3+,LGPLv2.1+,LGPLv3+_or_GPLv2+,The main library is licensed under GNU Lesser |
| libgssapi-krb5-2 | 1.21.3-5+deb13u1 | GPL-2,ISC,MIT |
| libhogweed6t64 | 3.10.1-1 | Expat,GAP,GPL-2,GPL-2+,GPL-3+ with Autoconf exception,LGPL-2+,LGPL-3+,LGPL-3+ or GPL-2+,public-domain |
| libidn2-0 | 2.3.8-2 | Expat,GPL-2+,GPL-3+,LGPL-3+,LGPL-3+ or GPL-2+,Unicode |
| libk5crypto3 | 1.21.3-5+deb13u1 | GPL-2,ISC,MIT |
| libkeyutils1 | 1.6.3-6 | GPL-2+,LGPL-2+ |
| libkrb5-3 | 1.21.3-5+deb13u1 | GPL-2,ISC,MIT |
| libkrb5support0 | 1.21.3-5+deb13u1 | GPL-2,ISC,MIT |
| liblastlog2-2 | 2.41.5-0+deb13u1 | BSD-2-clause,BSD-3-clause,BSD-4-clause,BSLA,Expat,GPL-2,GPL-2+,GPL-3+,ISC,LGPL,LGPL-2+,LGPL-2.1+,LGPL-3+,public-domain |
| libldap2 | 2.6.10+dfsg-1 | BSD-3-clause,BSD-3-clause-California,BSD-3-clause-variant,BSD-4-clause-California,Beerware,Expat,Expat-ISC,Expat-UNM,F5,FSF-unlimited,FSF-unlimited and GPL-2+ with Autoconf exception,FSF-unlimited and GPL-2+ with Libtool exception,FSF-unlimited and OpenLDAP-2.8,GPL-2+,GPL-2+ with Autoconf exception,GPL-2+ with Libtool exception,GPL-2+ with Libtool exception and GPL-3+ with Libtool exception and GPL-3+,GPL-3+,GPL-3+ with Autoconf exception,GPL-3+ with Libtool exception,JCG,MIT-XC,NeoSoft-permissive,OpenLDAP-2.8,OpenLDAP-2.8 and BSD-3-clause,OpenLDAP-2.8 and BSD-3-clause-variant,OpenLDAP-2.8 and BSD-4-clause-California,OpenLDAP-2.8 and Beerware,OpenLDAP-2.8 and Expat,OpenLDAP-2.8 and Expat-ISC,OpenLDAP-2.8 and Expat-UNM,OpenLDAP-2.8 and FSF-unlimited and GPL-2+ with Libtool exception,OpenLDAP-2.8 and JCG and UMich,OpenLDAP-2.8 and UMich,OpenLDAP-2.8 and UMich and F5,UMich,public-domain |
| liblz4-1 | 1.10.0-4 | BSD-2-clause,BSD-2-clause or GPL-2+,GPL-2+ |
| liblzma5 | 5.8.1-1+deb13u1 | ,0BSD,FSFUL,FSFULLR,GPL-2+,GPL-3.0-or-later-WITH-Autoconf-exception-macro,LGPL-2.1+,PD,PD-debian,noderivs,none,permissive-nowarranty |
| libmd0 | 1.1.0-2+b1 | BSD-2-clause,BSD-2-clause-NetBSD,BSD-3-clause,BSD-3-clause-Aaron-D-Gifford,Beerware,ISC,public-domain-md4,public-domain-md5,public-domain-sha1 |
| libmount1 | 2.41.5-0+deb13u1 | BSD-2-clause,BSD-3-clause,BSD-4-clause,BSLA,Expat,GPL-2,GPL-2+,GPL-3+,ISC,LGPL,LGPL-2+,LGPL-2.1+,LGPL-3+,public-domain |
| libncursesw6 | 6.5+20250216-2 | BSD-3-clause,MIT/X11,X11 |
| libnettle8t64 | 3.10.1-1 | Expat,GAP,GPL-2,GPL-2+,GPL-3+ with Autoconf exception,LGPL-2+,LGPL-3+,LGPL-3+ or GPL-2+,public-domain |
| libnghttp2-14 | 1.64.0-1.1+deb13u1 | BSD-2-clause,Expat,GPL-3+ with autoconf exception,MIT,all-permissive |
| libnghttp3-9 | 1.8.0-1 | FSFAP,FSFUL,FSFULLR,FSFULLR and MIT,GPL-2+ with Autoconf generic exception,GPL-2+ with Libtool Exception,GPL-3+,GPL-3+ with Autoconf generic exception,MIT |
| libngtcp2-16 | 1.11.0-1+deb13u1 | FSFAP,FSFUL,FSFULLR,FSFULLR and MIT,GPL-2+ with Autoconf generic exception,GPL-2+ with Libtool Exception,GPL-3+,GPL-3+ with Autoconf generic exception,MIT |
| libngtcp2-crypto-gnutls8 | 1.11.0-1+deb13u1 | FSFAP,FSFUL,FSFULLR,FSFULLR and MIT,GPL-2+ with Autoconf generic exception,GPL-2+ with Libtool Exception,GPL-3+,GPL-3+ with Autoconf generic exception,MIT |
| libp11-kit0 | 0.25.5-3 | Apache-2.0,BSD-3-clause,FSFAP,FSFULLR,GPL-2+ with Autoconf-data exception,GPL-3+ with Autoconf-data exception,ISC,LGPL-2.1+,X11,customFSFUL,customFSFULLRWD |
| libpam-modules | 1.7.0-5 | BSD-3-clause or GPL,BSD-tcp_wrappers,Beerware,GPL-2,GPL-2+,GPL-3,GPL-3+ with Bison exception,LGPL-2+,public-domain |
| libpam-modules-bin | 1.7.0-5 | BSD-3-clause or GPL,BSD-tcp_wrappers,Beerware,GPL-2,GPL-2+,GPL-3,GPL-3+ with Bison exception,LGPL-2+,public-domain |
| libpam-runtime | 1.7.0-5 | BSD-3-clause or GPL,BSD-tcp_wrappers,Beerware,GPL-2,GPL-2+,GPL-3,GPL-3+ with Bison exception,LGPL-2+,public-domain |
| libpam0g | 1.7.0-5 | BSD-3-clause or GPL,BSD-tcp_wrappers,Beerware,GPL-2,GPL-2+,GPL-3,GPL-3+ with Bison exception,LGPL-2+,public-domain |
| libpcre2-8-0 | 10.46-1~deb13u1 | BSD-2-clause,BSD-3-clause,BSD-3-clause-Cambridge with BINARY LIBRARY-LIKE PACKAGES exception,X11,public-domain |
| libperl5.40 | 5.40.1-6+deb13u1 | Artistic,Artistic or GPL-1+,Artistic or GPL-1+ or Artistic-dist,Artistic-2,Artistic-dist,BSD-3-clause,BSD-3-clause-GENERIC,BSD-3-clause-with-weird-numbering,BSD-4-clause-POWERDOG,BZIP,CC0-1.0,DONT-CHANGE-THE-GPL,Expat,Expat or GPL-1+ or Artistic,FSFAP,GPL-1+,GPL-1+ or Artistic,GPL-1+ or Artistic or Artistic-dist,GPL-1+ or Artistic, and BSD-3-clause-GENERIC,GPL-1+ or Artistic, and BSD-4-clause-POWERDOG,GPL-1+ or Artistic, and Expat,GPL-1+ or Artistic, and Unicode,GPL-2+,GPL-2+ or Artistic,GPL-3+-WITH-BISON-EXCEPTION,LGPL-2.1,REGCOMP,REGCOMP, and GPL-1+ or Artistic,SDBM-PUBLIC-DOMAIN,TEXT-TABS,Unicode,ZLIB |
| libpsl5t64 | 0.21.2-1.1+b1 | Chromium,MIT,gnulib |
| libreadline8t64 | 8.2-6 | GFDL-NIV-1.3+,GPL-2+,GPL-3,GPL-3+,ISC-no-attribution |
| librtmp1 | 2.4+20151223.gitfa8646d.1-2+b5 | GPL-2,LGPL-2.1 |
| libsasl2-2 | 2.1.28+dfsg1-9 | BSD-2-clause,BSD-2-clause and MIT-CMU,BSD-2.2-clause,BSD-3-Clause-Attribution,BSD-3-Clause-Attribution and IBM-as-is,BSD-3-Clause-Attribution and MIT-Export,BSD-3-clause,BSD-3-clause-JANET,BSD-3-clause-JANET and BSD-3-Clause-Attribution,BSD-3-clause-PADL,BSD-3-clause-PADL and MIT-OpenVision,BSD-4-clause-UC,FSFULLR,FSFULLR and MIT-CMU,GPL-3,GPL-3+,IBM-as-is,MIT-CMU,MIT-Export,MIT-OpenVision,OpenLDAP,RSA-MD |
| libsasl2-modules-db | 2.1.28+dfsg1-9 | BSD-2-clause,BSD-2-clause and MIT-CMU,BSD-2.2-clause,BSD-3-Clause-Attribution,BSD-3-Clause-Attribution and IBM-as-is,BSD-3-Clause-Attribution and MIT-Export,BSD-3-clause,BSD-3-clause-JANET,BSD-3-clause-JANET and BSD-3-Clause-Attribution,BSD-3-clause-PADL,BSD-3-clause-PADL and MIT-OpenVision,BSD-4-clause-UC,FSFULLR,FSFULLR and MIT-CMU,GPL-3,GPL-3+,IBM-as-is,MIT-CMU,MIT-Export,MIT-OpenVision,OpenLDAP,RSA-MD |
| libseccomp2 | 2.6.0-2 | LGPL-2.1 |
| libselinux1 | 3.8.1-1 | GPL-2,public-domain |
| libsemanage-common | 3.8.1-1 | GPL-2,LGPL-2.1+ |
| libsemanage2 | 3.8.1-1 | GPL-2,LGPL-2.1+ |
| libsepol2 | 3.8.1-1 | GPL-2,GPL-2+,LGPL-2.1+,Zlib |
| libsmartcols1 | 2.41.5-0+deb13u1 | BSD-2-clause,BSD-3-clause,BSD-4-clause,BSLA,Expat,GPL-2,GPL-2+,GPL-3+,ISC,LGPL,LGPL-2+,LGPL-2.1+,LGPL-3+,public-domain |
| libsqlite3-0 | 3.46.1-7+deb13u1 | GPL-2+,public-domain |
| libssh2-1t64 | 1.11.1-1+deb13u2 | BSD3,ISC |
| libssl3t64 | 3.5.7-1~deb13u2 | Apache-2.0,Artistic,Artistic or GPL-1+,GPL-1+ |
| libstdc++6 | 14.2.0-19 | GPL-2,GPL-3,GPL-3.0,GPL-3.0.,ISC,LGPL-2.1,LGPL-2.1.,MIT,Zlib |
| libsystemd0 | 257.13-1~deb13u1 | CC0-1.0,Expat,GPL-2 with Linux-syscall-note exception,GPL-2+,LGPL-2.1+,public-domain |
| libtasn1-6 | 4.20.0-2+deb13u1 | GPL-3.,LGPL-2.1 |
| libtinfo6 | 6.5+20250216-2 | BSD-3-clause,MIT/X11,X11 |
| libudev1 | 257.13-1~deb13u1 | CC0-1.0,Expat,GPL-2 with Linux-syscall-note exception,GPL-2+,LGPL-2.1+,public-domain |
| libunistring5 | 1.3-2 | BSD-3-clause or LGPL-2.1+,BSD-3-clause or LGPL-3+,FreeSoftware,GFDL-1.2+ or GPL-3+ or LGPL-3,GFDL-1.3+,GPL-2+,GPL-2+ with distribution exception,GPL-2+ with distribution exception, Expat and GPL-2+,GPL-3+,ISC or LGPL-2.1+,LGPL-2+,LGPL-2+ or LGPL-3+,LGPL-2.1+,LGPL-3,LGPL-3+,Unicode-DFS-2016,X11,bsd-3-clause,gfdl-1.2+,gfdl-1.3+,isc,public-domain,unicode-dfs-2016 |
| libuuid1 | 2.41.5-0+deb13u1 | BSD-2-clause,BSD-3-clause,BSD-4-clause,BSLA,Expat,GPL-2,GPL-2+,GPL-3+,ISC,LGPL,LGPL-2+,LGPL-2.1+,LGPL-3+,public-domain |
| libxxhash0 | 0.8.3-2 | BSD-2-clause,BSD-2-clause or GPL-2+,GPL-2+ |
| libzstd1 | 1.5.7+dfsg-1 | BSD-3-clause,BSD-3-clause or GPL-2,Expat,GPL-2,zlib |
| login | 1:4.16.0-2+really2.41.5-0+deb13u1 | BSD-2-clause,BSD-3-clause,BSD-4-clause,BSLA,Expat,GPL-2,GPL-2+,GPL-3+,ISC,LGPL,LGPL-2+,LGPL-2.1+,LGPL-3+,public-domain |
| login.defs | 1:4.17.4-2 | BSD-3-clause,GPL-1,GPL-2+ |
| mawk | 1.3.4.20250131-1 | CC-BY-3.0,GPL-2.0-only,X11 |
| mount | 2.41.5-0+deb13u1 | BSD-2-clause,BSD-3-clause,BSD-4-clause,BSLA,Expat,GPL-2,GPL-2+,GPL-3+,ISC,LGPL,LGPL-2+,LGPL-2.1+,LGPL-3+,public-domain |
| ncurses-base | 6.5+20250216-2 | BSD-3-clause,MIT/X11,X11 |
| ncurses-bin | 6.5+20250216-2 | BSD-3-clause,MIT/X11,X11 |
| netbase | 6.5 | GPL-2 |
| openssl | 3.5.7-1~deb13u2 | Apache-2.0,Artistic,Artistic or GPL-1+,GPL-1+ |
| openssl-provider-legacy | 3.5.7-1~deb13u2 | Apache-2.0,Artistic,Artistic or GPL-1+,GPL-1+ |
| passwd | 1:4.17.4-2 | BSD-3-clause,GPL-1,GPL-2+ |
| perl | 5.40.1-6+deb13u1 | Artistic,Artistic or GPL-1+,Artistic or GPL-1+ or Artistic-dist,Artistic-2,Artistic-dist,BSD-3-clause,BSD-3-clause-GENERIC,BSD-3-clause-with-weird-numbering,BSD-4-clause-POWERDOG,BZIP,CC0-1.0,DONT-CHANGE-THE-GPL,Expat,Expat or GPL-1+ or Artistic,FSFAP,GPL-1+,GPL-1+ or Artistic,GPL-1+ or Artistic or Artistic-dist,GPL-1+ or Artistic, and BSD-3-clause-GENERIC,GPL-1+ or Artistic, and BSD-4-clause-POWERDOG,GPL-1+ or Artistic, and Expat,GPL-1+ or Artistic, and Unicode,GPL-2+,GPL-2+ or Artistic,GPL-3+-WITH-BISON-EXCEPTION,LGPL-2.1,REGCOMP,REGCOMP, and GPL-1+ or Artistic,SDBM-PUBLIC-DOMAIN,TEXT-TABS,Unicode,ZLIB |
| perl-base | 5.40.1-6+deb13u1 | Artistic,Artistic or GPL-1+,Artistic or GPL-1+ or Artistic-dist,Artistic-2,Artistic-dist,BSD-3-clause,BSD-3-clause-GENERIC,BSD-3-clause-with-weird-numbering,BSD-4-clause-POWERDOG,BZIP,CC0-1.0,DONT-CHANGE-THE-GPL,Expat,Expat or GPL-1+ or Artistic,FSFAP,GPL-1+,GPL-1+ or Artistic,GPL-1+ or Artistic or Artistic-dist,GPL-1+ or Artistic, and BSD-3-clause-GENERIC,GPL-1+ or Artistic, and BSD-4-clause-POWERDOG,GPL-1+ or Artistic, and Expat,GPL-1+ or Artistic, and Unicode,GPL-2+,GPL-2+ or Artistic,GPL-3+-WITH-BISON-EXCEPTION,LGPL-2.1,REGCOMP,REGCOMP, and GPL-1+ or Artistic,SDBM-PUBLIC-DOMAIN,TEXT-TABS,Unicode,ZLIB |
| perl-modules-5.40 | 5.40.1-6+deb13u1 | Artistic,Artistic or GPL-1+,Artistic or GPL-1+ or Artistic-dist,Artistic-2,Artistic-dist,BSD-3-clause,BSD-3-clause-GENERIC,BSD-3-clause-with-weird-numbering,BSD-4-clause-POWERDOG,BZIP,CC0-1.0,DONT-CHANGE-THE-GPL,Expat,Expat or GPL-1+ or Artistic,FSFAP,GPL-1+,GPL-1+ or Artistic,GPL-1+ or Artistic or Artistic-dist,GPL-1+ or Artistic, and BSD-3-clause-GENERIC,GPL-1+ or Artistic, and BSD-4-clause-POWERDOG,GPL-1+ or Artistic, and Expat,GPL-1+ or Artistic, and Unicode,GPL-2+,GPL-2+ or Artistic,GPL-3+-WITH-BISON-EXCEPTION,LGPL-2.1,REGCOMP,REGCOMP, and GPL-1+ or Artistic,SDBM-PUBLIC-DOMAIN,TEXT-TABS,Unicode,ZLIB |
| readline-common | 8.2-6 | GFDL-NIV-1.3+,GPL-2+,GPL-3,GPL-3+,ISC-no-attribution |
| sed | 4.9-2+deb13u1 | BSD-4-clause-UC,BSL-1,GFDL-NIV-1.3+,GPL-3+,GPL-3+ and ISC,ISC,X11,pcre |
| sqv | 1.3.0-3+b2 | LGPL-2.0-or-later |
| sysvinit-utils | 3.14-4 | GPL-2.0,GPL-2.0+,GPL-3.0,LGPL-2.1+ |
| tar | 1.35+dfsg-3.1 | GPL-2+,GPL-3+,GPL-3+ with Bison exception,LGPL-2.1+,LGPL-3+ |
| tzdata | 2026b-0+deb13u1 | public-domain |
| util-linux | 2.41.5-0+deb13u1 | BSD-2-clause,BSD-3-clause,BSD-4-clause,BSLA,Expat,GPL-2,GPL-2+,GPL-3+,ISC,LGPL,LGPL-2+,LGPL-2.1+,LGPL-3+,public-domain |
| zlib1g | 1:1.3.dfsg+really1.3.1-1+b1 | Zlib |
