// Minimal stand-in for the few QtCore pieces TexasSolver's console solver uses,
// so it builds without Qt. Written for this build; not part of TexasSolver.
#pragma once
#include <string>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <sstream>
#include <iostream>

class QString {
public:
    std::string s;
    QString() {}
    QString(const char* c) : s(c ? c : "") {}
    QString(const std::string& x) : s(x) {}
    static QString fromStdString(const std::string& x) { return QString(x); }
    static QString fromLocal8Bit(const char* c) { return QString(c); }
    std::string toStdString() const { return s; }
    std::string toLocal8Bit() const { return s; }
    bool contains(const QString& sub) const { return s.find(sub.s) != std::string::npos; }
    QString& replace(const QString& from, const QString& to) {
        if (from.s.empty()) return *this;
        size_t p = 0;
        while ((p = s.find(from.s, p)) != std::string::npos) { s.replace(p, from.s.size(), to.s); p += to.s.size(); }
        return *this;
    }
    QString& operator+=(const QString& o) { s += o.s; return *this; }
    friend QString operator+(const QString& a, const QString& b) { return QString(a.s + b.s); }
};

namespace QIODevice { enum OpenMode { ReadOnly = 1 }; }

class QFile {
public:
    std::string path; std::ifstream f;
    explicit QFile(const QString& p) : path(p.s) {}
    bool open(int) { f.open(path, std::ios::binary); return f.is_open(); }
    long long read(char* d, long long n) { f.read(d, n); return f.gcount(); }
    void close() { if (f.is_open()) f.close(); }
};

class QTextStream {
public:
    QFile* file;
    explicit QTextStream(QFile* f) : file(f) {}
    bool atEnd() { return file->f.peek() == EOF; }
    QString readLine() {
        std::string l; std::getline(file->f, l);
        if (!l.empty() && l.back() == '\r') l.pop_back();
        return QString(l);
    }
};

// qDebug(): items separated by spaces, one line per statement, flushed (Qt prints these to stderr).
class QDebug {
public:
    std::ostringstream os; bool first = true;
    QDebug() {}
    QDebug(const QDebug&) {}
    ~QDebug() { os << '\n'; std::string t = os.str(); fwrite(t.data(), 1, t.size(), stderr); fflush(stderr); }
    QDebug& noquote() { return *this; }
    template <class T> QDebug& put(const T& v) { if (!first) os << ' '; first = false; os << v; return *this; }
    QDebug& operator<<(const QString& v) { return put(v.s); }
    QDebug& operator<<(const std::string& v) { return put(v); }
    QDebug& operator<<(const char* v) { return put(v); }
    template <class T> QDebug& operator<<(const T& v) { return put(v); }
};
inline QDebug qDebug() { return QDebug(); }

class QObject { public: static QString tr(const char* s) { return QString(s); } };
class QTranslator {};
