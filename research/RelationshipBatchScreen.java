import java.sql.*;
import java.util.*;

/** Isolated JDBC/SQL screening; no Hibernate mapping, permissions, or HTTP requests. */
public class RelationshipBatchScreen {
  static final String SELECT = "select i.uid,i.id from item i join relationship r on r.id=i.rid "
      + "where (r.from_id=i.id or r.bidirectional) and not r.deleted and ";
  record Result(List<String> values, int queries) {}
  static Result query(Connection c, List<Integer> uids, boolean batch) throws SQLException {
    List<String> out=new ArrayList<>();
    int queries=0;
    try(var ps=c.prepareStatement(SELECT+(batch?"i.uid=any(?)":"i.uid=?"))) {
      if(batch){
        var array=c.createArrayOf("integer",uids.toArray(Integer[]::new));
        try {
          ps.setArray(1,array);
          queries++;
          try(var rs=ps.executeQuery()){while(rs.next())out.add(rs.getInt(1)+":"+rs.getInt(2));}
        } finally {array.free();}
      }else{
        for(int uid:uids){
          ps.setInt(1,uid);
          queries++;
          try(var rs=ps.executeQuery()){while(rs.next())out.add(rs.getInt(1)+":"+rs.getInt(2));}
        }
      }
    }
    Collections.sort(out);
    return new Result(out,queries);
  }
  static double med(long[] ns){Arrays.sort(ns);return ns[ns.length/2]/1e6;}
  public static void main(String[] args) throws Exception {
    try(var c=DriverManager.getConnection(args[0],"postgres",args[1])){
      try(var s=c.createStatement()){
        s.execute("create table relationship(id int primary key, from_id int, bidirectional bool, deleted bool)");
        s.execute("create table item(id int primary key,rid int references relationship,uid int)");
        s.execute("insert into relationship select g,g*2,g%3=0,g%11=0 from generate_series(1,70000) g");
        s.execute("insert into item select id*2,id,(id%25000)+1 from relationship");
        s.execute("insert into item select id*2+1,id,((id+5000)%25000)+1 from relationship");
        s.execute("create index on item(uid)");
        s.execute("analyze");
      }
      for(int count:new int[]{10,50,100,500,1000}){
        List<Integer> uids=new ArrayList<>();
        for(int i=0;i<count;i++)uids.add(i*13+1);
        for(int i=0;i<2;i++)if(!query(c,uids,false).values.equals(query(c,uids,true).values))throw new AssertionError();
        long[] b=new long[5],a=new long[5]; int hits=0;
        for(int i=0;i<5;i++){
          long t=System.nanoTime();Result x,y;
          if(i%2==0){
            x=query(c,uids,false);b[i]=System.nanoTime()-t;t=System.nanoTime();
            y=query(c,uids,true);a[i]=System.nanoTime()-t;
          }else{
            y=query(c,uids,true);a[i]=System.nanoTime()-t;t=System.nanoTime();
            x=query(c,uids,false);b[i]=System.nanoTime()-t;
          }
          if(!x.values.equals(y.values))throw new AssertionError("output mismatch");
          hits=x.values.size();
        }
        System.out.printf(Locale.ROOT,"uids=%d rows=%d baseline=%.3f ms batch=%.3f ms statements=%d/1 outputs match%n",count,hits,med(b),med(a),count);
      }
    }
  }
}
